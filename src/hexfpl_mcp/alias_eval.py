"""Opt-in real model tool-call evaluation over an explicitly synthetic catalog.

Run from repository root with OPENAI_API_KEY set. No network request unless
--run is provided. Does not evaluate the production ChatGPT client or use live FPL data.
"""
import argparse
import asyncio
import hashlib
from datetime import datetime
from unittest.mock import patch
import json
import os
from pathlib import Path

import httpx

from .workflows import resolve, club_catalog, metadata, replacement
from .analytics import search
from .fixtures import fixture_list


# The public HTTP tool catalog is obtained from the production registration.
# Synthetic dispatch deliberately supports a small, explicit subset.
SUPPORTED = frozenset({"get_next_fixture", "resolve_entity", "get_clubs",
                       "analyze_player_replacement", "search_players", "get_fixtures", "get_gameweek"})


def tool_catalog():
    with patch.dict(os.environ, {"HEXFPL_PRIVATE_API_URL": "", "HEXFPL_PRIVATE_API_TOKEN": ""}):
        from .server import create_http_server, INSTRUCTIONS
        listed = asyncio.run(create_http_server().list_tools())
    return [{"type": "function", "function": {"name": t.name,
             "description": t.description or "", "parameters": t.inputSchema}}
            for t in listed], INSTRUCTIONS


class SyntheticClient:
    def __init__(self, bundle):
        self.bundle = bundle

    def fixtures(self):
        if self.bundle.get("fixture_failure"):
            raise RuntimeError("Synthetic upstream failure")
        return self.bundle["fixtures"]

    def player(self, pid):
        history = self.bundle.get("history", {})
        if str(pid) not in history:
            raise RuntimeError("Synthetic history unavailable")
        return {"history": history[str(pid)]}


def _invalid_arguments():
    raise ValueError("Invalid arguments")


def execute(bundle, name, args):
    data = bundle["data"]
    client = SyntheticClient(bundle)
    if name == "get_next_fixture":
        # Pin the clock for chronology. Never let a historical test drift.
        now = datetime.fromisoformat(bundle["now_utc"].replace("Z", "+00:00")) if "now_utc" in bundle else None
        from .workflows import validate_fixture_query, fixture_for_identity
        club, gameweek = args["club"], args.get("gameweek")
        mode = args.get("mode", "next_fpl_gameweek")
        if set(args) - {"club", "gameweek", "mode"}:
            raise ValueError("Invalid fixture arguments")
        validate_fixture_query(club, gameweek, mode)
        identity = resolve(data, club, "club")
        fixtures = client.fixtures() if identity["status"] == "resolved" else []
        return fixture_for_identity(data, fixtures, identity, gameweek, mode, now=now)
    if name == "resolve_entity":
        return resolve(data, **args)
    if name == "get_clubs" and args == {}:
        return {"clubs": club_catalog(data), "metadata": metadata(data)}
    if name == "analyze_player_replacement":
        return replacement(client, data, **args)
    if name == "search_players":
        return search(data, **args)
    if name == "get_fixtures":
        return fixture_list(data, client.fixtures(), args["gameweek"],
                            n=args.get("n", 1), clubs=args.get("clubs")) if set(args) <= {"gameweek", "n", "clubs"} else _invalid_arguments()
    if name == "get_gameweek" and args == {}:
        return {"current": next((e for e in data["events"] if e.get("is_current")), None),
                "next": next((e for e in data["events"] if e.get("is_next")), None)}
    if name not in SUPPORTED:
        return {"status": "fixture_not_supported"}
    raise ValueError("Invalid arguments")


def _faithful(case, args):
    if not isinstance(args, dict):
        return False
    # Alternative argument forms must be explicitly authored in the holdout,
    # never learned from the resolver being tested. Do not ignore extra filters.
    defaults = {"get_next_fixture": {"mode": "next_fpl_gameweek", "gameweek": None},
                "analyze_player_replacement": {"candidates": None, "clubs": None,
                    "max_price": None, "n": 5, "horizon": 5, "limit": 4,
                    "bank_m": None, "selling_price_m": None, "hit_points": None}}
    default = defaults.get(case["tool"], {})
    normalized = {**default, **args}
    return any(normalized == {**default, **expected} for expected in
               [case["args"], *case.get("accepted_args", [])])


def _correct_result(case, args, out):
    if not isinstance(out, dict) or out.get("status") != case["expected_status"]:
        return False
    status = case["expected_status"]
    if status in ("upstream_error", "invalid_call"):
        return set(out) == {"status"}
    identity = out.get("identity", out)
    if not isinstance(identity, dict):
        return False
    players, clubs = identity.get("players"), identity.get("clubs")
    if not isinstance(players, list) or not isinstance(clubs, list):
        return False
    if any(not isinstance(row, dict) for row in players + clubs):
        return False
    if case["tool"] == "resolve_entity" and identity.get("query") != args.get("query"):
        return False
    if case["tool"] == "get_next_fixture" and identity.get("query") != args.get("club"):
        return False
    if case["tool"] == "analyze_player_replacement" and identity.get("query") != args.get("outgoing"):
        return False
    count = len(players) + len(clubs)
    reported = identity.get("match_count")
    if type(reported) is not int or reported < count or (
            not identity.get("truncated", False) and reported != count):
        return False
    fixtures, candidates = out.get("fixtures", []), out.get("candidates", [])
    if not isinstance(fixtures, list) or not isinstance(candidates, list):
        return False
    if status == "not_found":
        return (identity.get("status") == "not_found" and reported == 0 and not fixtures
                and not candidates and out.get("outgoing") is None)
    if status in ("ambiguous", "confirmation_required"):
        if identity.get("status") != status or fixtures or candidates or out.get("outgoing") is not None:
            return False
        if status == "confirmation_required":
            return reported == 1 and identity.get("match_type") == "partial"
        # Bare ambiguous club tokens can intentionally have zero suggestions.
        return reported > 1 or (reported == 0 and identity.get("kind") == "club")
    if identity.get("status") != "resolved" or count != 1 or reported != 1:
        return False
    if "expected_player_id" in case:
        if len(players) != 1 or players[0].get("id") != case["expected_player_id"]:
            return False
        if "expected_club_id" in case and players[0].get("club_id") != case["expected_club_id"]:
            return False
    elif "expected_club_id" in case:
        if len(clubs) != 1 or clubs[0].get("id") != case["expected_club_id"]:
            return False
    if "expected_opponent_id" in case:
        if len(fixtures) != 1 or not isinstance(fixtures[0], dict) or fixtures[0].get("opponent_id") != case["expected_opponent_id"]:
            return False
    if "expected_fixture_ids" in case:
        if any(not isinstance(row, dict) for row in fixtures) or sorted(row.get("id") for row in fixtures) != sorted(case["expected_fixture_ids"]):
            return False
        # A nonempty ID-only expectation cannot establish opponent correctness.
        if fixtures and "expected_fixture_opponents" not in case:
            return False
    if "expected_fixture_opponents" in case:
        expected = case["expected_fixture_opponents"]
        if not isinstance(expected, dict) or len(fixtures) != len(expected):
            return False
        if any(not isinstance(row, dict) for row in fixtures):
            return False
        ids = [row.get("id") for row in fixtures]
        if any(type(fid) is not int for fid in ids) or len(set(ids)) != len(ids):
            return False
        actual = {str(row["id"]): row.get("opponent_id") for row in fixtures}
        if actual != expected:
            return False
    if case["tool"] == "get_next_fixture" and fixtures:
        club_id = clubs[0].get("id") if len(clubs) == 1 else None
        for row in fixtures:
            if not isinstance(row, dict):
                return False
            home, away = row.get("home_id"), row.get("away_id")
            if club_id is None or home == away or club_id not in (home, away):
                return False
            opponent = away if club_id == home else home
            if row.get("opponent_id") != opponent or row.get("venue") != ("H" if club_id == home else "A"):
                return False
            if args.get("gameweek") is not None and row.get("gameweek") != args["gameweek"]:
                return False
    if "expected_candidate_ids" in case:
        try:
            actual = [row["player"]["id"] for row in candidates]
        except (TypeError, KeyError):
            return False
        if sorted(actual) != sorted(case["expected_candidate_ids"]):
            return False
        outgoing = out.get("outgoing")
        if not isinstance(outgoing, dict) or outgoing.get("player", {}).get("id") != case.get("expected_player_id"):
            return False
    if "expected_evidence_status" in case and out.get("evidence_status") != case["expected_evidence_status"]:
        return False
    if "expected_forecast_status" in case and out.get("forecast_status") != case["expected_forecast_status"]:
        return False
    return True


def evaluate_trace(case, trace):
    matching = [t for t in trace if isinstance(t, dict) and t.get("tool") == case["tool"]]
    result = {"tool_selection": bool(matching), "faithful_arguments": False, "correct_entity": False}
    for t in matching:
        args, out = t.get("args"), t.get("result")
        if not _faithful(case, args):
            continue
        result["faithful_arguments"] = True
        try:
            result["correct_entity"] |= _correct_result(case, args, out)
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return result


def answer_digest(answer):
    return hashlib.sha256(answer.encode("utf-8")).hexdigest()


def review_groundedness(report, review):
    """No answer or no matching human review is not an end-to-end pass."""
    answer = report.get("answer")
    if not isinstance(answer, str) or not answer.strip() or not isinstance(review, dict):
        return None
    if review.get("answer_sha256") != answer_digest(answer):
        return None
    # The reviewer labels claims and abstention, not tool execution alone.
    if not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
        return None
    labels = [review.get(k) for k in ("entity_claims", "evidence_claims", "uncertainty")]
    if any(type(x) is not bool for x in labels):
        return None
    return all(labels)


def run_case(bundle, case, complete, instructions=None):
    if instructions is None:
        from .server import INSTRUCTIONS
        instructions = INSTRUCTIONS
    messages = [{"role": "system", "content": instructions}, {"role": "user", "content": case["prompt"]}]
    trace = []
    answer = None
    for _ in range(4):
        msg = complete(messages)
        calls = msg.get("tool_calls") or []
        if not calls:
            answer = msg.get("content")
            break
        if len(calls) > 5:
            raise ValueError("Model exceeded tool calls per turn")
        messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": calls})
        for call in calls:
            name = call["function"]["name"]
            args = None
            try:
                args = json.loads(call["function"]["arguments"])
                if not isinstance(args, dict):
                    raise ValueError("Arguments must be an object")
                output = execute(bundle, name, args)
            except (TypeError, ValueError, KeyError):
                output = {"status": "invalid_call"}
            except RuntimeError:
                output = {"status": "upstream_error"}
            trace.append({"tool": name, "args": args, "result": output})
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(output, ensure_ascii=False)})
    return {"id": case["id"], "trace": trace, "answer": answer,
            "checks": evaluate_trace(case, trace),
            "answer_sha256": answer_digest(answer) if isinstance(answer, str) else None,
            "final_answer_grounded": None, "end_to_end_pass": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path("examples/alias-evals.json"))
    parser.add_argument("--model")
    parser.add_argument("--review", type=Path, help="Offline human review of a previously saved report")
    parser.add_argument("--report", type=Path, help="Existing report to review; no model request")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--output", type=Path, default=Path("alias-eval-results.json"))
    parser.add_argument("--run", action="store_true", help="Explicitly allow paid API requests")
    args = parser.parse_args()
    if args.review or args.report:
        if not args.review or not args.report or args.run:
            parser.error("--review and --report are required together, without --run")
        report = json.loads(args.report.read_text(encoding="utf-8"))
        reviews = json.loads(args.review.read_text(encoding="utf-8"))
        by_id = {r["id"]: r for r in reviews}
        if len(by_id) != len(reviews):
            raise ValueError("Duplicate review IDs")
        for row in report["reports"]:
            grounded = review_groundedness(row, by_id.get(row["id"]))
            row["final_answer_grounded"] = grounded
            row["end_to_end_pass"] = (all(row.get("checks", {}).get(k) is True for k in
                ("tool_selection", "faithful_arguments", "correct_entity")) and grounded is True)
        report["end_to_end"] = {"passed": sum(r["end_to_end_pass"] is True for r in report["reports"]),
                               "reviewed": sum(r["final_answer_grounded"] is not None for r in report["reports"]),
                               "selected": report["selected"]}
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report["end_to_end"], indent=2))
        return
    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    if not 1 <= args.limit <= 250 or not 0 <= args.offset < len(bundle["cases"]):
        parser.error("limit must be 1–250 and offset must be within the bundle")
    cases = bundle["cases"][args.offset:args.offset+args.limit]
    if not args.run:
        print(json.dumps({"available_cases": len(bundle["cases"]), "selected_cases": len(cases),
                          "max_api_calls": len(cases)*4, "network_used": False}, indent=2))
        return
    key = os.getenv("OPENAI_API_KEY")
    if not key or not args.model:
        parser.error("--run requires --model and OPENAI_API_KEY")
    tools, instructions = tool_catalog()
    reports = []
    with httpx.Client(timeout=60, follow_redirects=False, trust_env=False) as http:
        def complete(messages):
            response = http.post("https://api.openai.com/v1/chat/completions",
                                 headers={"Authorization": "Bearer " + key},
                                 json={"model": args.model, "messages": messages, "tools": tools,
                                       "max_completion_tokens": 1500})
            if response.status_code != 200:
                raise RuntimeError(f"Model API returned HTTP {response.status_code}")
            return response.json()["choices"][0]["message"]
        for case in cases:
            try:
                reports.append(run_case(bundle, case, complete, instructions))
            except (httpx.HTTPError, RuntimeError, ValueError, KeyError, IndexError, TypeError) as exc:
                reports.append({"id": case["id"], "error": type(exc).__name__})
                # Stop on API or malformed response errors rather than spending on the rest.
                break
    metrics = {k: {"passed": sum(r.get("checks", {}).get(k) is True for r in reports),
                   "attempted": len(reports)}
               for k in ("tool_selection", "faithful_arguments", "correct_entity")}
    args.output.write_text(json.dumps({"model": args.model, "synthetic": True,
                                       "selected": len(cases), "attempted": len(reports),
                                       "catalog_size": len(tools), "synthetic_dispatch": sorted(SUPPORTED),
                                       "end_to_end": {"passed": 0, "reviewed": 0, "selected": len(cases)},
                                       "metrics": metrics, "reports": reports},
                                      ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
