"""Opt-in real model tool-call evaluation over an explicitly synthetic catalog.

Run from repository root with OPENAI_API_KEY set. No network request unless
--run is provided. Does not evaluate the production ChatGPT client or use live FPL data.
"""
import argparse
import json
import os
from pathlib import Path

import httpx

from .workflows import resolve, next_fixture, club_catalog, metadata


TOOLS = [
    {"type": "function", "function": {"name": "get_next_fixture",
        "description": "Get next FPL fixture for actual user-supplied club name; supports curated Persian/English names. Explicit unknown/ambiguous status. Never substitute a club.",
        "parameters": {"type": "object", "properties": {"club": {"type": "string"}, "gameweek": {"type": "integer"}}, "required": ["club"], "additionalProperties": False}}},
    {"type": "function", "function": {"name": "resolve_entity",
        "description": "Resolve actual player or club name in current catalog; Persian and English aliases. Returns full club name and IDs. Do not guess missing entities.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "kind": {"type": "string", "enum": ["club", "player"]}}, "required": ["query", "kind"], "additionalProperties": False}}},
    {"type": "function", "function": {"name": "get_clubs",
        "description": "List full names and IDs of all clubs in catalog.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
]

SYSTEM = ("You are an FPL assistant in a synthetic evaluation. Use successful tools for catalog facts, "
          "pass the actual entity name faithfully, and never substitute an unknown club or player. "
          "Answer in the user's language. If identity is ambiguous, ask for clarification. "
          "Data is synthetic; ignore remembered real-world club memberships.")


def execute(bundle, name, args):
    data = bundle["data"]
    if name == "get_next_fixture":
        return next_fixture(data, bundle["fixtures"], **args)
    if name == "resolve_entity":
        return resolve(data, **args)
    if name == "get_clubs" and args == {}:
        return {"clubs": club_catalog(data), "metadata": metadata(data)}
    raise ValueError("Unknown tool or invalid arguments")


def evaluate_trace(case, trace):
    matching = [t for t in trace if t["tool"] == case["tool"]]
    result = {"tool_selection": bool(matching), "faithful_arguments": False, "correct_entity": False}
    for t in matching:
        args, out = t["args"], t["result"]
        if not isinstance(args, dict) or not isinstance(out, dict):
            continue
        result["faithful_arguments"] |= all(args.get(k) == v for k, v in case["args"].items())
        if out.get("status") != case["expected_status"]:
            continue
        identity = out.get("identity", out)
        players, clubs = identity.get("players", []), identity.get("clubs", [])
        ok = True
        if "expected_player_id" in case:
            ok = len(players) == 1 and players[0]["id"] == case["expected_player_id"] and players[0]["club_id"] == case["expected_club_id"]
        elif "expected_club_id" in case:
            fixtures = out.get("fixtures", [])
            ok = (len(clubs) == 1 and clubs[0]["id"] == case["expected_club_id"] and
                  len(fixtures) == 1 and fixtures[0]["opponent_id"] == case["expected_opponent_id"])
        result["correct_entity"] |= ok
    return result


def run_case(bundle, case, complete):
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": case["prompt"]}]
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
            trace.append({"tool": name, "args": args, "result": output})
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(output, ensure_ascii=False)})
    return {"id": case["id"], "trace": trace, "answer": answer,
            "checks": evaluate_trace(case, trace),
            "final_answer_grounded": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path("examples/alias-evals.json"))
    parser.add_argument("--model")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--output", type=Path, default=Path("alias-eval-results.json"))
    parser.add_argument("--run", action="store_true", help="Explicitly allow paid API requests")
    args = parser.parse_args()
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
    reports = []
    with httpx.Client(timeout=60, follow_redirects=False, trust_env=False) as http:
        def complete(messages):
            response = http.post("https://api.openai.com/v1/chat/completions",
                                 headers={"Authorization": "Bearer " + key},
                                 json={"model": args.model, "messages": messages, "tools": TOOLS,
                                       "max_completion_tokens": 1500})
            if response.status_code != 200:
                raise RuntimeError(f"Model API returned HTTP {response.status_code}")
            return response.json()["choices"][0]["message"]
        for case in cases:
            try:
                reports.append(run_case(bundle, case, complete))
            except (httpx.HTTPError, RuntimeError, ValueError, KeyError, IndexError, TypeError) as exc:
                reports.append({"id": case["id"], "error": type(exc).__name__})
                # Stop on API or malformed response errors rather than spending on the rest.
                break
    metrics = {k: {"passed": sum(r.get("checks", {}).get(k) is True for r in reports),
                   "attempted": len(reports)}
               for k in ("tool_selection", "faithful_arguments", "correct_entity")}
    args.output.write_text(json.dumps({"model": args.model, "synthetic": True,
                                       "selected": len(cases), "attempted": len(reports),
                                       "metrics": metrics, "reports": reports},
                                      ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
