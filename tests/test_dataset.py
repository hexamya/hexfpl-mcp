from copy import deepcopy
import json
from pathlib import Path
import gzip

import pytest

from hexfpl_mcp.dataset import prepare, load_manifest


def bundle():
    events=[{"id":i,"deadline_time":f"2024-08-{d:02}T10:00:00Z",
             "finished":i<4,"data_checked":i<4} for i,d in [(1,10),(2,17),(3,24),(4,31)]]
    fixtures=[{"id":i,"event":i,"team_h":1,"team_a":2,
               "kickoff_time":f"2024-08-{d:02}T15:00:00Z","finished":i<4,"started":i<4}
              for i,d in [(1,10),(2,17),(3,24),(4,31)]]
    bootstrap={"events":events,"elements":[{"id":1,"team":1},{"id":2,"team":1}],
               "teams":[{"id":1},{"id":2}]}
    final=deepcopy(bootstrap)
    final["events"][-1].update(finished=True,data_checked=True)
    return {"schema_version":1,"authorized_use_attested":True,"permission_reference":"synthetic",
            "season":"2024/25","player_ids":[1,2],"rounds":[{"gameweek":4,
            "pre":{"captured_at_utc":"2024-08-30T12:00:00Z","source_ref":"synthetic-pre",
                   "schedule_complete":True,"bootstrap":bootstrap,"fixtures":fixtures,
                   "histories":{"1":{"captured_at_utc":"2024-08-29T12:00:00Z",
                      "source_ref":"synthetic-history","history_complete":True,
                      "data":{"history":[{"fixture":i,"round":i,"total_points":p,"minutes":90 if p else 0}
                                         for i,p in [(1,2),(2,0),(3,10)]]}}}},
            "post":{"captured_at_utc":"2024-09-01T12:00:00Z","source_ref":"synthetic-post",
                    "bootstrap":final,"live":{"elements":[{"id":1,"stats":{"total_points":8}}]}}}]}


def test_raw_adapter_and_missing_data():
    s,o,r=prepare(bundle())
    assert s[0]["players"][0]["target_fixture_ids"]==[4]
    assert s[0]["players"][0]["history_complete"] is True
    assert s[0]["players"][0]["history"][0]["available_at_utc"]=="2024-08-29T12:00:00+00:00"
    assert s[0]["players"][1]["history_complete"] is False
    assert o["outcomes"][0]["points"]==8
    assert r["overall"]["requested"]==2 and r["overall"]["paired"]==1
    assert r["predictions"][0]["estimate"]==5.3333
    assert r["predictions"][1]["actual"] is None


def test_missing_history_not_imputed():
    b=bundle()
    b["rounds"][0]["pre"]["histories"]["1"]["data"]["history"].pop(0)
    s,o,r=prepare(b)
    assert s[0]["players"][0]["history_complete"] is False
    assert r["overall"]["paired"]==0


@pytest.mark.parametrize("failure",["permission","late","unchecked","future","started","wrong_season","incomplete_schedule"])
def test_reject_invalid_archive(failure):
    b=bundle()
    pre,post=b["rounds"][0]["pre"],b["rounds"][0]["post"]
    if failure=="permission":
        b["authorized_use_attested"]=False
    elif failure=="late":
        pre["histories"]["1"]["captured_at_utc"]="2024-08-31T12:00:00Z"
    elif failure=="unchecked":
        post["bootstrap"]["events"][-1]["data_checked"]=False
    elif failure=="future":
        pre["histories"]["1"]["data"]["history"].append({"fixture":4,"round":4})
    elif failure=="started":
        pre["fixtures"][-1]["started"]=True
    elif failure=="wrong_season":
        b["season"]="2025/26"
    elif failure=="incomplete_schedule":
        pre["schedule_complete"]=False
    with pytest.raises(ValueError):
        prepare(b)


def test_manifest_local_gzip_and_hashes(tmp_path):
    b=bundle()
    pre,post=b["rounds"][0]["pre"],b["rounds"][0]["post"]
    for index,(part,key) in enumerate(((pre,"bootstrap"),(pre,"fixtures"),(post,"bootstrap"),
                                      (post,"live"),(pre["histories"]["1"],"data"))):
        name=f"raw-{index}.json.gz"
        (tmp_path/name).write_bytes(gzip.compress(json.dumps(part[key]).encode()))
        part[key]=name
    path=tmp_path/"manifest.json"
    path.write_text(json.dumps(b))
    loaded,hashes=load_manifest(path)
    assert len(hashes)==6 and prepare(loaded)[2]["overall"]["paired"]==1
    pre["fixtures"]="../outside.json"
    path.write_text(json.dumps(b))
    with pytest.raises(ValueError):
        load_manifest(path)
