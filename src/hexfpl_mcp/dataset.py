"""Prepare local, caller-authorized raw FPL archives for chronological replay.

No downloading, inference of capture times, or reconstruction of historical
schedules from end-of-season data.
"""
import argparse
import gzip
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .forecast import _positive_id, _time
from .backtest import evaluate

MAX_FILE = 16 * 1024 * 1024
MAX_TOTAL = 256 * 1024 * 1024


def indexed(rows, key="id"):
    result = {}
    for row in rows:
        i = row[key]
        if not _positive_id(i) or i in result:
            raise ValueError("Invalid or duplicate identifier")
        result[i] = row
    return result


def _text(v):
    if not isinstance(v, str) or not v.strip() or len(v)>2000:
        raise ValueError("Source references must be nonempty strings")
    return v


def _event(bootstrap, gw):
    return indexed(bootstrap["events"])[gw]


def _season_guard(bootstrap, season):
    # FPL GW1 deadline is a season identity check, not a capture timestamp.
    first = _time(_event(bootstrap,1)["deadline_time"], "GW1 deadline")
    if str(first.year) != season[:4]:
        raise ValueError("Bootstrap does not match declared season")


def prepare_round(season, gw, ids, pre, post, *, now=None):
    now = now or datetime.now(timezone.utc)
    cutoff = _time(pre["captured_at_utc"], "pre-deadline capture")
    closed = _time(post["captured_at_utc"], "final outcome capture")
    _text(pre["source_ref"])
    _text(post["source_ref"])
    if pre["schedule_complete"] is not True:
        raise ValueError("Require an attested complete pre-deadline fixture archive")
    b, final = pre["bootstrap"], post["bootstrap"]
    _season_guard(b,season)
    _season_guard(final,season)
    event, final_event = _event(b,gw), _event(final,gw)
    deadline = _time(event["deadline_time"], "deadline")
    if not cutoff < deadline < closed <= now:
        raise ValueError("Require pre-deadline capture and later finalized capture")
    if _time(final_event["deadline_time"], "final deadline") != deadline:
        raise ValueError("Deadline changed; review source captures")
    if event.get("finished") is True or event.get("data_checked") is True:
        raise ValueError("Target is already finished in pre-deadline capture")
    if final_event.get("finished") is not True or final_event.get("data_checked") is not True:
        raise ValueError("Target outcome is not marked finished and data_checked")
    fixtures = indexed(pre["fixtures"])
    catalog = indexed(b["elements"])
    events = indexed(b["events"])
    teams = indexed(b["teams"])
    checked = {i for i,e in events.items() if i<gw and e.get("finished") is True and e.get("data_checked") is True}
    eligible = {fid:f for fid,f in fixtures.items() if f.get("event") in checked and f.get("finished") is True}
    # Refuse apparent target results in the input fixture archive.
    target = {fid:f for fid,f in fixtures.items() if f.get("event")==gw}
    if any(f.get("started") is True or f.get("finished") is True or f.get("finished_provisional") is True for f in target.values()):
        raise ValueError("Target fixture started in pre-deadline archive")
    players = []
    for pid in ids:
        if pid not in catalog:
            raise ValueError("Predetermined cohort player absent in pre-deadline catalog")
        club = catalog[pid]["team"]
        if club not in teams:
            raise ValueError("Unknown player club")
        def for_club(f):
            return club in (f["team_h"],f["team_a"])
        target_ids = sorted(fid for fid,f in target.items() if for_club(f))
        expected = {fid for fid,f in eligible.items() if for_club(f)}
        summary = pre["histories"].get(str(pid))
        rows = []
        complete = False
        if summary is not None:
            # Only a frozen element-summary captured at or before the bundle cutoff.
            captured = _time(summary["captured_at_utc"], "history capture")
            _text(summary["source_ref"])
            if captured>cutoff:
                raise ValueError("History capture is later than pre-deadline bundle")
            raw = indexed(summary["data"]["history"], "fixture")
            if any(type(r.get("round")) is not int or r["round"]>=gw for r in raw.values()):
                raise ValueError("Target/future gameweek present in historical archive")
            observed = set()
            for fid,r in raw.items():
                if fid not in eligible:
                    continue  # prior round not confirmed at snapshot; never train on it
                fx = eligible[fid]
                if r["round"]!=fx["event"]:
                    raise ValueError("History round and fixture archive disagree")
                kickoff = _time(fx["kickoff_time"], "fixture kickoff")
                if not kickoff<captured:
                    raise ValueError("History was captured before fixture kickoff")
                if r.get("kickoff_time") is not None and _time(r["kickoff_time"],"history kickoff")!=kickoff:
                    raise ValueError("History kickoff and fixture archive disagree")
                observed.add(fid)
                rows.append({"fixture_id":fid,"gameweek":fx["event"],
                             "kickoff_utc":kickoff.isoformat(),"available_at_utc":captured.isoformat(),
                             "points":r.get("total_points"),"minutes":r.get("minutes")})
            # Conservative coverage: all checked current-club matches must be
            # represented, and no checked history for another club. Transfers,
            # missing records and midseason additions can lead to abstention.
            complete = bool(expected) and observed==expected and summary["history_complete"] is True
        players.append({"player_id":pid,"history_complete":complete,
                        "target_fixture_ids":target_ids,"history":rows})
    live = indexed(post["live"]["elements"])
    outcomes = []
    for pid in ids:
        if pid in live:
            points = live[pid].get("stats",{}).get("total_points")
            if points is not None:
                outcomes.append({"gameweek":gw,"player_id":pid,"points":points,
                                 "finalized_at_utc":closed.isoformat()})
    return {"season":season,"target_gameweek":gw,"as_of_utc":cutoff.isoformat(),
            "deadline_utc":deadline.isoformat(),"players":players}, outcomes


def prepare(bundle, *, now=None):
    if bundle["schema_version"]!=1 or bundle["authorized_use_attested"] is not True:
        raise ValueError("Explicit authorization attestation and schema_version=1 required")
    _text(bundle["permission_reference"])
    season = bundle["season"]
    if not isinstance(season,str) or len(season)!=7:
        raise ValueError("Invalid season")
    ids = bundle["player_ids"]
    if not 1<=len(ids)<=200 or any(not _positive_id(i) for i in ids) or len(set(ids))!=len(ids):
        raise ValueError("Predetermined cohort must have 1–200 distinct player IDs")
    rounds = bundle["rounds"]
    if not 1<=len(rounds)<=38:
        raise ValueError("Supply 1–38 rounds")
    snapshots, outcomes = [], []
    for row in sorted(rounds,key=lambda r:r["gameweek"]):
        gw = row["gameweek"]
        if type(gw) is not int or not 1<=gw<=38:
            raise ValueError("Invalid gameweek")
        snapshot, actual = prepare_round(season,gw,ids,row["pre"],row["post"],now=now)
        snapshots.append(snapshot)
        outcomes.extend(actual)
    outcome_data = {"season":season,"outcomes":outcomes}
    report = evaluate(snapshots,outcome_data,now=now)
    return snapshots,outcome_data,report


def load_manifest(path):
    """Resolve explicit local JSON/gz files within the manifest directory."""
    root = path.resolve().parent
    hashes = {}
    total = 0
    def load(relative):
        nonlocal total
        if not isinstance(relative,str) or not relative:
            raise ValueError("Expected local relative file path")
        rel = Path(relative)
        file = (root/rel).resolve()
        if rel.is_absolute() or not file.is_relative_to(root) or not file.is_file():
            raise ValueError("Input must be a local file within manifest directory")
        with file.open("rb") as fh:
            raw = fh.read(MAX_FILE+1)
        if len(raw)>MAX_FILE:
            raise ValueError("Input file too large")
        hashes[str(file.relative_to(root))] = hashlib.sha256(raw).hexdigest()
        if file.suffix==".gz":
            import io
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as fh:
                raw=fh.read(MAX_FILE+1)
        total+=len(raw)
        if len(raw)>MAX_FILE or total>MAX_TOTAL:
            raise ValueError("Decoded archive exceeds size limit")
        return json.loads(raw)
    bundle=load(path.name)
    for row in bundle["rounds"]:
        pre,post=row["pre"],row["post"]
        for part,key in ((pre,"bootstrap"),(pre,"fixtures"),(post,"bootstrap"),(post,"live")):
            part[key]=load(part[key])
        for history in pre["histories"].values():
            history["data"]=load(history["data"])
    return bundle,hashes


def main():
    parser=argparse.ArgumentParser(description="Prepare authorized local FPL archives")
    parser.add_argument("--manifest",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True,help="New output directory")
    args=parser.parse_args()
    try:
        bundle,hashes=load_manifest(args.manifest)
        snapshots,outcomes,report=prepare(bundle)
        args.output.mkdir(parents=True,exist_ok=False)
        for name,data in (("snapshots.json",snapshots),("outcomes.json",outcomes),
                          ("preparation-report.json",{"adapter":"raw_fpl_archive_v1",
                          "input_sha256":hashes,"overall":report["overall"],
                          "authorization_verified":False,"capture_provenance_verified":False})):
            (args.output/name).write_text(json.dumps(data,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    except (OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError):
        parser.error("Invalid archive manifest, missing evidence or output directory already exists; see docs/dataset-preparation.md")


if __name__=="__main__":
    main()
