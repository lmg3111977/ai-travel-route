"""배포 후 S4 확인 스크립트: 검사 함수와, 앱(가짜 LLM·가짜 구글)에 직접 붙인 9회 실행."""
import importlib.util
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import llm, main, pipeline
from app.contract import jst_today
from app.repo import FIXTURE_PATH, FixtureRepository, StationRow

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "verify_s4.py"
START = {"lat": 34.6664, "lng": 135.5010}


@pytest.fixture
def vs():
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("verify_s4", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ev_place(pid, lat, lng=135.5010):
    return {"type": "place", "id": pid, "lat": lat, "lng": lng}


def ev_leg(frm, to, mode="walk", estimated=False, url="https://maps?travelmode=walking", poly="abc"):
    return {"from": frm, "to": to, "mode": mode, "estimated": estimated, "maps_url": url, "polyline": poly}


def test_parse_sse_reads_data_lines(vs):
    lines = ["event: accepted", 'data: {"type":"accepted","rec_id":"r"}', "", ": ping", "",
             'data: {"type":"done","rec_id":"r","fallback":false}']
    assert [e["type"] for e in vs.parse_sse(lines)] == ["accepted", "done"]


def station(sid, lat, lines=()):
    return StationRow(id=sid, name_ja=sid, name_ko=None, lat=lat, lng=135.5010, lines=tuple(lines))


def test_check_run_flags_transit_leg_without_badge_and_closed_place(vs):
    events = [ev_place("a", 34.6700), ev_place("b", 34.7000),
              {"type": "route", "order": ["a", "b"], "legs": [
                  ev_leg("start", "a"), ev_leg("a", "b", mode="transit_est", estimated=False,
                                               url="https://maps?travelmode=walking", poly=None)]},
              {"type": "done", "rec_id": "r", "fallback": False}]
    r = vs.check_run(events, START, {"a": (3,), "b": None}, weekday=3)
    assert r["closed_violations"] == ["a"]
    assert r["transit_legs"] == 1 and r["transit_missing"] == ["a→b"]
    assert r["walk_polylines"] == 1 and r["done"]


def test_check_run_accepts_transit_estimate_with_link(vs):
    events = [ev_place("b", 34.7000),
              {"type": "route", "order": ["b"], "legs": [
                  ev_leg("start", "b", mode="transit_est", estimated=True,
                         url="https://maps?travelmode=transit", poly=None)]},
              {"type": "done", "rec_id": "r", "fallback": False}]
    r = vs.check_run(events, START, {}, weekday=1)
    assert r["transit_legs"] == 1 and r["transit_missing"] == [] and r["closed_violations"] == []


def test_long_walk_leg_must_be_within_tie_of_transit(vs):
    # 3.8km 도보(약 62분): 역 데이터가 없으면 옛 전철 식(약 20분)보다 2분 넘게 느려 실패
    far = [ev_place("b", 34.7000),
           {"type": "route", "order": ["b"], "legs": [ev_leg("start", "b")]},
           {"type": "done", "rec_id": "r", "fallback": False}]
    r = vs.check_run(far, START, {}, weekday=1)
    assert r["long_walk_bad"] == ["start→b"]
    assert not vs.run_once(lambda body: [*(f'data: {__import__("json").dumps(e)}' for e in far), ""],
                           {}, START, {"b": ()}, 1)["ok"]
    # 1.3km 도보(22분) vs 다른 노선 전철(약 20분 이상): 2분 안이라 서버가 도보를 고를 수 있음 → 통과
    lat = START["lat"] + 1300 / 111_195
    near = [ev_place("c", lat), {"type": "route", "order": ["c"], "legs": [ev_leg("start", "c")]},
            {"type": "done", "rec_id": "r", "fallback": False}]
    sts = [station("sa", START["lat"] + 200 / 111_195, ["A線"]), station("sb", lat - 200 / 111_195, ["B線"])]
    assert vs.check_run(near, START, {}, weekday=1, stations=sts)["long_walk_bad"] == []


def test_run_once_marks_slow_run_failed(vs):
    ticks = iter([0.0, 61.0])
    events = ['data: {"type":"done","rec_id":"r","fallback":false}', ""]
    r = vs.run_once(lambda body: events, {}, START, {}, 1, clock=lambda: next(ticks))
    assert r["done"] and r["seconds"] == 61.0 and not r["ok"]


def test_nine_runs_against_fake_app_all_pass(vs):
    svc = pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=llm.PromptFakeLLM(),
                            model=llm.MODELS["haiku"], llm_label="fake")
    main.app.dependency_overrides[main.get_services] = lambda: svc
    try:
        client = TestClient(main.app)
        city = client.get("/api/cities").json()[0]

        def stream(body):
            with client.stream("POST", "/api/routes", json=body) as r:
                assert r.status_code == 200
                yield from r.iter_lines()
        closed = {r.id: r.closed_days for r in svc.repo.places("osaka")}
        day = jst_today() + timedelta(days=1)
        stations = svc.repo.stations("osaka")
        results = [vs.run_once(stream, dict(cond, trip_date=day.isoformat()),
                               city["start_points"][cond["start_point"]], closed, day.isoweekday(), stations=stations)
                   for cond in vs.SETS for _ in range(vs.RUNS_PER_SET)]
    finally:
        main.app.dependency_overrides.clear()
    assert len(results) == 9
    assert all(r["ok"] for r in results), results
    assert sum(r["transit_legs"] for r in results) > 0  # 전철 추정 구간이 실제로 검사됐다


def test_route_place_missing_from_closed_days_fails(vs):
    """서버와 휴무 정보 출처가 다르면(id 불일치) 휴무 위반 0으로 통과하지 않는다."""
    events = ['data: {"type":"place","id":"x","lat":34.67,"lng":135.501}', "",
              'data: {"type":"route","order":["x"],"legs":[{"from":"start","to":"x","mode":"walk","estimated":false,'
              '"maps_url":"u","polyline":"p"}]}', "", 'data: {"type":"done","rec_id":"r","fallback":false}', ""]
    r = vs.run_once(lambda body: events, {}, START, {"other": ()}, 1)
    assert r["unknown_ids"] == ["x"] and not r["ok"]
    assert vs.run_once(lambda body: events, {}, START, {"x": ()}, 1)["ok"]


def test_done_without_route_fails(vs):
    r = vs.run_once(lambda body: ['data: {"type":"done","rec_id":"r","fallback":false}', ""], {}, START, {}, 1)
    assert r["done"] and r["legs"] == 0 and not r["ok"]


def test_stream_exception_records_failed_run(vs):
    def broken(body):
        yield 'data: {"type":"accepted","rec_id":"r"}'
        raise ConnectionError("reset")
    r = vs.run_once(broken, {}, START, {}, 1)
    assert not r["ok"] and r["error"].startswith("ConnectionError")


def test_all_walks_without_polyline_is_flagged(vs):
    assert vs.walk_polylines_missing([{"legs": 3, "transit_legs": 1, "walk_polylines": 0}] * 9)
    assert not vs.walk_polylines_missing([{"legs": 3, "transit_legs": 1, "walk_polylines": 1}])
    assert not vs.walk_polylines_missing([{"legs": 2, "transit_legs": 2, "walk_polylines": 0}])


def test_stream_headers_send_job_secret_without_printing(vs, monkeypatch, capsys):
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    deploy = "https://api-368650278995.asia-northeast1.run.app"
    assert vs.bypass_headers(deploy) == {"X-Job-Secret": "s3cret-value"}
    assert vs.bypass_headers("http://localhost:8000") == {"X-Job-Secret": "s3cret-value"}
    assert vs.bypass_headers("http://127.0.0.1:8000") == {"X-Job-Secret": "s3cret-value"}
    assert vs.bypass_headers("http://api.run.app") == {}  # 평문 원격 주소에는 안 보냄
    assert vs.bypass_headers("https://api.run.app") == {}  # 배포 주소가 아닌 https 호스트에도 안 보냄
    assert vs.bypass_headers("https://example.com") == {}
    assert vs.bypass_headers("http://example.com") == {}
    assert vs.bypass_headers("http://api-368650278995.asia-northeast1.run.app") == {}  # 배포 호스트라도 평문은 안 보냄
    monkeypatch.setattr(vs, "env_value", lambda name: None)
    assert vs.bypass_headers(deploy) == {}
    assert "s3cret-value" not in capsys.readouterr().out
