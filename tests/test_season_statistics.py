import json
from datetime import datetime, timezone, timedelta
import pytest
from pydantic import TypeAdapter
from hexfpl_mcp.season_statistics import club_stats, player_stats, rank_players
from hexfpl_mcp.schemas import ClubStatisticsResult, AdvancedPlayerStatisticsResult, PlayerMetricRanking

NOW = datetime(2026,12,11,tzinfo=timezone.utc)
DATA = {"teams":[{"id":1,"code":10,"name":"A","short_name":"A"},{"id":2,"code":20,"name":"B","short_name":"B"}],
        "events":[{"id":1,"finished":True,"data_checked":True},{"id":2,"finished":True,"data_checked":False}],
        "elements":[{"id":i,"code":100+i,"web_name":str(i),"team":1 if i<3 else 2,"element_type":3 if i<3 else 4,
                     "minutes":90*i,"expected_goals":str(i/2)} for i in (1,2,3)]}
FIXTURES = [{"id":1,"event":1,"finished":True,"team_h":1,"team_a":2,"team_h_score":2,"team_a_score":0},
            {"id":2,"event":2,"finished":True,"team_h":2,"team_a":1,"team_h_score":9,"team_a_score":0}]


def write(tmp_path, monkeypatch, kind, rows):
    monkeypatch.setenv("HEXFPL_STATS_SNAPSHOT_DIR",str(tmp_path))
    (tmp_path/f"{kind}.json").write_text(json.dumps({"schema_version":1,"season":"2026/27","kind":kind,"rows":rows}))


def row(i,code,metrics,**kwargs):
    return {"id":i,"code":code,"metrics":metrics,"fetched_at_utc":NOW.isoformat(),**kwargs}


def test_checked_clubs_and_venue(tmp_path,monkeypatch):
    write(tmp_path,monkeypatch,"clubs",[row(1,10,{"xg":2.4,"xga":0.2},games_played=1),
                                       row(2,20,{"xg":0.5},games_played=2)])
    r=TypeAdapter(ClubStatisticsResult).validate_python(club_stats(DATA,FIXTURES,now=NOW))
    assert r["clubs"][0]["metrics"]["match_points"]==3
    assert r["clubs"][0]["metrics"]["xg"]==2.4
    assert r["clubs"][1]["metrics"]["xg"] is None
    assert r["advanced_club_count"]==1
    r=club_stats(DATA,FIXTURES,venue="away",now=NOW)
    assert r["clubs"][0]["metrics"]["played"]==0 and r["advanced_club_count"]==0


def test_player_null_coverage_per90(tmp_path,monkeypatch):
    write(tmp_path,monkeypatch,"players",[row(1,101,{"shots":3,"xgot":1.1}),row(2,102,{"shots":4}),
                                          row(3,999,{"shots":999})])
    r=TypeAdapter(AdvancedPlayerStatisticsResult).validate_python(player_stats(DATA,[1,2,3],NOW))
    assert r["advanced_player_count"]==2 and r["players"][2]["metrics"]["shots"] is None
    r=TypeAdapter(PlayerMetricRanking).validate_python(rank_players(DATA,"shots",per_90=True,limit=1,now=NOW))
    assert r["players"][0]["player_id"]==1 and r["players"][0]["value"]==3
    assert r["missing_metric_count"]==1 and r["next_offset"]==1
    assert rank_players(DATA,"shots",position="MID",min_minutes=120,now=NOW)["players"][0]["player_id"]==2
    assert rank_players(DATA,"xg",now=NOW)["players"][0]["player_id"]==3


def test_stale_bad_unknown_and_symlink(tmp_path,monkeypatch):
    write(tmp_path,monkeypatch,"players",[row(1,101,{"shots":3})])
    assert player_stats(DATA,[1],NOW+timedelta(days=4))["advanced_player_count"]==0
    write(tmp_path,monkeypatch,"players",[row(1,101,{"secret":3})])
    assert rank_players(DATA,"shots",now=NOW)["players"]==[]
    path=tmp_path/"players.json"
    target=tmp_path/"target.json"
    path.rename(target)
    path.symlink_to(target)
    assert player_stats(DATA,[1],NOW)["advanced_player_count"]==0


def test_inputs_and_duplicate_fixtures():
    with pytest.raises(ValueError): rank_players(DATA,"nonsense")
    with pytest.raises(ValueError): player_stats(DATA,[1,1])
    with pytest.raises(ValueError): club_stats(DATA,FIXTURES+[FIXTURES[0]],now=NOW)
    with pytest.raises(ValueError): rank_players(DATA,"minutes",per_90=True)
