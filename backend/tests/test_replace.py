"""R2b POST /api/routes/replace: 한 장소를 그 rec의 같은 테마 후보로 바꾸고 순서·구간·타임라인을 다시 계산한다(Claude 안 부름)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import guard, llm, main, pipeline, routing, search
from app import recommend as recommend_mod
from app.repo import FIXTURE_PATH, FixtureRepository
from tests.test_routes import BODY, parse_sse

SEED = 1


class CountingLLM:
    def __init__(self) -> None:
        self.inner, self.calls = llm.PromptFakeLLM(), 0

    async def stream(self, model, system, user):
        self.calls += 1
        async for chunk in self.inner.stream(model, system, user):
            yield chunk


@pytest.fixture
def svc():
    return pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=CountingLLM(), model=llm.MODELS["haiku"],
                             walker=routing.FakeWalkRouter())


@pytest.fixture
def client(svc):
    main.app.dependency_overrides[main.get_services] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.pop(main.get_services, None)


def recommend(client, svc, **kw):
    events = parse_sse(client.post("/api/routes", json={**BODY, **kw}).text)
    assert events[-1][0] == "done"
    rec = svc.repo.rec_logs[-1]
    themes = {d["id"]: d["theme"] for e, d in events if e == "place"}
    return rec, themes


def body(rec, replace_id, **kw):
    order = rec["result"]["order"]
    return {"rec_id": rec["id"], "replace_id": replace_id, "kept_ids": order, "exclude_ids": [], **kw}


def same_theme_spares(rec, themes, replace_id, repo):
    theme = themes[replace_id]
    by_id = {r.id: r for r in repo.places("osaka")}
    return [c for c in rec["candidate_ids"] if by_id[c].theme == theme and c not in rec["result"]["order"]]


def test_replace_picks_same_theme_unused_candidate_and_reroutes_without_claude(client, svc):
    rec, themes = recommend(client, svc, seed=SEED)
    calls = svc.llm.calls
    old = rec["result"]["order"][0]
    r = client.post("/api/routes/replace", json=body(rec, old))
    assert r.status_code == 200, r.text
    out = r.json()
    new = out["place"]["id"]
    assert new in rec["candidate_ids"] and new not in rec["result"]["order"]
    assert out["place"]["theme"] == themes[old]
    assert out["intro"]["id"] == new and out["intro"]["basis"] == "template"
    route = out["route"]
    assert sorted(route["order"]) == sorted([*(i for i in rec["result"]["order"] if i != old), new])
    assert [leg["to"] for leg in route["legs"]] == route["order"]
    assert route["legs"][0]["from"] == "start"
    for key in ("timeline", "arrive", "depart", "stay_min"):  # P1c(D-071 ⑩): 바꾸기 응답에도 시각·체류 없음
        assert f'"{key}"' not in r.text
    assert svc.llm.calls == calls  # Claude(가짜 LLM)를 부르지 않는다


def test_replace_respects_exclude_ids(client, svc):
    rec, themes = recommend(client, svc)
    old = rec["result"]["order"][0]
    spares = same_theme_spares(rec, themes, old, svc.repo)
    assert len(spares) >= 2
    # 상한(P2)은 test_replace_keeps_the_recs_leg_cap이 본다. 남긴 한 후보가 상한을 넘으면 사양대로 409라 여기선 끈다
    rec["result"]["limits"]["leg_cap"] = None
    r = client.post("/api/routes/replace", json=body(rec, old, exclude_ids=spares[:-1]))
    assert r.status_code == 200 and r.json()["place"]["id"] == spares[-1]


def test_replace_uses_stored_scores_same_objective_as_recommend(client, svc):
    # P1: 남은 곳 + 후보마다 목적식으로 고른다. rec에 남긴 점수가 크게 높은 후보가 이동이 조금 늘어도 뽑힌다
    rec, themes = recommend(client, svc)
    old = rec["result"]["order"][0]
    spares = same_theme_spares(rec, themes, old, svc.repo)
    assert set(rec["result"]["scores"]) == set(rec["candidate_ids"])
    rec["result"]["limits"]["leg_cap"] = None  # 점수만 본다(P2 상한은 test_replace_keeps_the_recs_leg_cap)
    for want in (spares[0], spares[-1]):
        rec["result"]["scores"] = {**{c: 0 for c in rec["candidate_ids"]}, want: 10}
        r = client.post("/api/routes/replace", json=body(rec, old))
        assert r.status_code == 200 and r.json()["place"]["id"] == want


def test_replace_old_rec_without_scores_picks_least_travel(client, svc):
    rec, themes = recommend(client, svc)
    old = rec["result"]["order"][0]
    del rec["result"]["scores"]  # P1 전 rec: 모두 기본 점수 → 이동(+ 같은 테마 연속 벌점)이 가장 적은 후보
    del rec["result"]["limits"]  # P2 전 rec: 상한 없음, 범위는 요청 조건 그대로
    out = client.post("/api/routes/replace", json=body(rec, old)).json()
    kept = [i for i in rec["result"]["order"] if i != old]
    rows = {r.id: r for r in svc.repo.places("osaka")}
    city = next(c for c in svc.repo.cities() if c.code == "osaka")
    start = city.start_points["namba"]  # P4 전 rec: limits·conditions에 출발점이 없으면 난바
    spares = same_theme_spares(rec, themes, old, svc.repo)
    pts = {"start": (start["lat"], start["lng"])} | {i: (rows[i].lat, rows[i].lng) for i in [*kept, *spares]}
    m = routing.minutes_table(pts, svc.repo.stations("osaka"))
    flat = {i: {rows[i].theme: search.DEFAULT_SCORE} for i in pts if i != "start"}
    assert len({rows[i].theme for i in rec["candidate_ids"]}) >= 2  # 후보 테마 2개 이상 → 바꾸기도 테마 벌점(추천과 같게)
    lam = recommend_mod.RANGES[rec["conditions"]["range"]].lam
    best = max(spares, key=lambda c: search.best_route([*kept, c], flat, m, k_range=(len(kept) + 1,) * 2, lam=lam,
                                                       same_theme_penalty=pipeline.SAME_THEME_PENALTY)[0])
    assert out["place"]["id"] == best


def test_replace_with_no_candidate_left_is_not_enough(client, svc):
    rec, themes = recommend(client, svc)
    old = rec["result"]["order"][0]
    spares = same_theme_spares(rec, themes, old, svc.repo)
    r = client.post("/api/routes/replace", json=body(rec, old, exclude_ids=spares))
    assert r.status_code == 409
    assert r.json()["type"] == "error" and r.json()["code"] == "NOT_ENOUGH_CANDIDATES"


def test_unknown_or_expired_rec_is_404(client, svc):
    rec, _ = recommend(client, svc)
    old = rec["result"]["order"][0]
    r = client.post("/api/routes/replace", json=body(rec, old, rec_id=str(uuid.uuid4())))
    assert r.status_code == 404 and r.json()["code"] == "REC_NOT_FOUND"
    rec["created_at"] = datetime.now(timezone.utc) - timedelta(hours=25)  # 24시간 지난 rec
    r = client.post("/api/routes/replace", json=body(rec, old))
    assert r.status_code == 404 and r.json()["code"] == "REC_NOT_FOUND"


@pytest.mark.parametrize("patch", [
    {"replace_id": "pl_fx_99"},           # 루트에 없는 장소
    {"kept_ids": ["pl_fx_98"]},           # 그 rec의 후보가 아닌 장소
    {"rec_id": "not-a-uuid"},
    {"exclude_ids": [f"pl_x{i}" for i in range(41)]},
])
def test_invalid_replace_request_is_422(client, svc, patch):
    rec, _ = recommend(client, svc)
    b = body(rec, rec["result"]["order"][0])
    if "kept_ids" in patch:
        patch = {"kept_ids": [*b["kept_ids"], *patch["kept_ids"]]}
    r = client.post("/api/routes/replace", json={**b, **patch})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST"


def test_replace_rate_limit_uses_its_own_key(client, svc):
    g = guard.Guard(limiter=guard.MemoryLimiter(), ip_cap=1, replace_ip_cap=2)
    main.app.dependency_overrides[main.get_guard] = lambda: g
    rec, _ = recommend(client, svc)  # 추천 1회로 추천 IP 몫(1)을 다 씀
    old = rec["result"]["order"][0]
    for _ in range(2):  # 바꾸기는 따로 센다
        assert client.post("/api/routes/replace", json=body(rec, old)).status_code == 200
    r = client.post("/api/routes/replace", json=body(rec, old))
    assert r.status_code == 429 and r.json()["code"] == "RATE_LIMITED"
    hour = guard.hour_start(datetime.now(timezone.utc))
    ip = guard.ip_key(guard.client_ip(None, "testclient"), g.ip_hash_key)
    assert g.limiter.count(ip, hour) == 1 and g.limiter.count("replace:" + ip, hour) == 2


def test_replace_counts_google_calls_and_returns_unused():
    class RealWalk(routing.FakeWalkRouter):
        real_calls = True

    live = pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=CountingLLM(), model=llm.MODELS["haiku"],
                             walker=RealWalk(), llm_label="claude-haiku-5-5")
    g = guard.Guard(limiter=guard.MemoryLimiter())
    main.app.dependency_overrides[main.get_services] = lambda: live
    main.app.dependency_overrides[main.get_guard] = lambda: g
    try:
        c = TestClient(main.app)
        rec, _ = recommend(c, live)
        day = guard.la_day_start(datetime.now(timezone.utc))
        before = (g.limiter.count("google:place", day), g.limiter.count("google:routes", day),
                  g.limiter.count("global:rec", guard.jst_day_start(datetime.now(timezone.utc))))
        r = c.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0]))
        assert r.status_code == 200
        walks = sum(1 for leg in r.json()["route"]["legs"] if leg["mode"] == "walk")
        assert g.limiter.count("google:place", day) == before[0]  # D-068: 영업 확인 없음(Places 0)
        assert g.limiter.count("google:routes", day) == before[1] + walks
        assert g.limiter.count("global:rec", guard.jst_day_start(datetime.now(timezone.utc))) == before[2]
    finally:
        main.app.dependency_overrides.pop(main.get_services, None)


def test_db_get_rec_log_reads_done_rec_within_ttl(monkeypatch):
    from app import repo as repo_mod

    seen = {}

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            seen["sql"], seen["params"] = sql, params
            row = ("r1", {"duration": "full"}, ["pl_a"], {"order": ["pl_a"]}) if params[0] == "r1" else None
            return type("Cur", (), {"fetchone": lambda self: row})()

    db = repo_mod.DbRepository("postgresql://x")
    monkeypatch.setattr(db, "_connect", lambda: Conn())
    assert db.get_rec_log("r1") == {"id": "r1", "conditions": {"duration": "full"}, "candidate_ids": ["pl_a"],
                                    "result": {"order": ["pl_a"]}}
    assert "status = 'done'" in seen["sql"] and seen["params"][1] == repo_mod.REC_REPLACE_TTL
    assert db.get_rec_log("nope") is None


def test_route_place_gone_from_data_is_404_not_422(client, svc):
    rec, _ = recommend(client, svc)
    order = rec["result"]["order"]
    gone = order[-1]
    places = svc.repo._places
    svc.repo._places = [p for p in places if p.id != gone]  # 데이터를 다시 적재해 그 장소가 빠진 경우
    r = client.post("/api/routes/replace", json=body(rec, order[0]))
    assert r.status_code == 404 and r.json()["code"] == "REC_NOT_FOUND"


def test_replace_works_after_recommend_with_note(client, svc):
    """R3: rec_log.conditions에는 note가 없다 → 바꾸기는 note 없이 그 조건으로 동작한다."""
    events = parse_sse(client.post("/api/routes", json={**BODY, "note": "야경 좋아함"}).text)
    assert events[-1][0] == "done"
    rec = svc.repo.rec_logs[-1]
    assert "note" not in rec["conditions"]
    r = client.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0]))
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("kw", [dict(range="near"), dict(range="near", less_walking=True), dict(range="far")])
def test_replace_keeps_the_recs_leg_cap(client, svc, kw):
    """성공 기준 ②: 바꾸기 결과도 추천 때 쓴 한 번 이동 상한(완화 포함)을 넘지 않고, 걷기 적게면 도보 상한도 지킨다."""
    for seed in (1, 2):
        rec, themes = recommend(client, svc, seed=seed, **kw)
        cap = rec["result"]["limits"]["leg_cap"]
        for rid in rec["result"]["order"][:2]:
            r = client.post("/api/routes/replace", json=body(rec, rid))
            if r.status_code == 409:
                continue
            assert r.status_code == 200
            order = r.json()["route"]["order"]
            by_id = {p.id: p for p in svc.repo.places("osaka")}
            start = svc.repo.cities()[0].start_points["namba"]
            pts = {"start": (start["lat"], start["lng"])} | {i: (by_id[i].lat, by_id[i].lng) for i in order}
            ch = routing.choice_table(pts, svc.repo.stations("osaka"),
                                      *routing.walking(kw.get("less_walking", False)))
            seq = ["start", *order]
            assert all(ch[(a, b)].minutes <= cap for a, b in zip(seq, seq[1:]))
            assert [lg["mode"] for lg in r.json()["route"]["legs"]] == [ch[(a, b)].mode for a, b in zip(seq, seq[1:])]


def test_replace_with_every_candidate_over_cap_is_409(client, svc):
    rec, themes = recommend(client, svc, seed=SEED, range="near")
    rec["result"]["limits"]["leg_cap"] = 0  # 어느 후보로 바꿔도 상한을 넘게
    r = client.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0]))
    assert r.status_code == 409 and r.json()["code"] == "NOT_ENOUGH_CANDIDATES"


def test_replace_uses_the_start_point_chosen_at_recommend_time(client, svc):
    """P4: 바꾸기는 추천 때 고른 출발점(limits.start_point)을 그대로 쓰고 route.start로 보낸다."""
    events = parse_sse(client.post("/api/routes", json={**BODY, "seed": SEED, "note": "우메다역에서 출발"}).text)
    (route,) = [d for e, d in events if e == "route"]
    rec = svc.repo.rec_logs[-1]
    assert route["start"]["code"] == rec["result"]["limits"]["start_point"] == "umeda"
    out = client.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0])).json()
    assert out["route"]["start"] == route["start"]


def test_replace_pool_skips_kept_brands_dedupes_and_puts_chains_last():
    # 추천과 같게: 남은 곳(꼭 갈 곳·지도 선택 포함)과 같은 브랜드는 빼고, 같은 브랜드는 앞 한 곳만, 전국 체인은 뒤로
    from dataclasses import replace as dc_replace
    from app import replace
    rows = [r for r in FixtureRepository(FIXTURE_PATH).places("osaka") if r.theme == "food"][:5]
    named = [dc_replace(r, name_ko=n, name_local="") for r, n in zip(rows, (
        "스키야 난바점", "라멘 하나 본점", "라멘 하나 우메다점", "로컬 식당 미나미", "이치란 난바점"))]
    kept = [dc_replace(rows[0], id="kept", name_ko="이치란 도톤보리점", name_local="")]
    preferred, rest = replace.pool_order(named, kept)
    assert [r.name_ko for r in preferred] == ["라멘 하나 본점", "로컬 식당 미나미", "스키야 난바점"]
    # 뺀 곳은 버리지 않고 뒤 묶음으로(앞 묶음에 상한 안 후보가 없을 때만 고름 — 바꾸기 실패를 새로 만들지 않음)
    assert [r.name_ko for r in rest] == ["라멘 하나 우메다점", "이치란 난바점"]


def test_replace_uses_same_theme_penalty_like_recommend(client, svc, monkeypatch):
    rec, themes = recommend(client, svc, seed=SEED)
    seen = []
    real = search.best_route

    def spy(*a, **kw):
        seen.append(kw.get("same_theme_penalty", 0.0))
        return real(*a, **kw)

    monkeypatch.setattr(search, "best_route", spy)
    r = client.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0]))
    assert r.status_code == 200 and seen and set(seen) == {pipeline.SAME_THEME_PENALTY}  # 테마 2개(BODY)


def test_replace_falls_back_to_deduped_brand_when_others_break_the_leg_cap(client, svc, monkeypatch):
    # 브랜드 중복으로 뺀 후보만 상한 안이면 그 후보로 바꾼다(중복 제거가 바꾸기 실패를 새로 만들지 않게)
    import math
    from dataclasses import replace as dc_replace
    rec, themes = recommend(client, svc, seed=SEED)
    order = rec["result"]["order"]
    old = order[0]
    spares = same_theme_spares(rec, themes, old, svc.repo)
    assert len(spares) >= 2
    by_id = {r.id: r for r in svc.repo.places("osaka")}
    renamed = {**by_id,
               order[1]: dc_replace(by_id[order[1]], name_ko="라멘 하나 본점", name_local=""),
               spares[0]: dc_replace(by_id[spares[0]], name_ko="라멘 하나 난바점", name_local="")}
    svc.repo.places = lambda city: list(renamed.values())
    real = search.best_route

    def cap_breaks_other_spares(ids, *a, **kw):  # 다른 후보는 모두 한 번 이동 상한을 넘는다고 본다
        return (-math.inf, []) if set(ids) & set(spares[1:]) else real(ids, *a, **kw)

    monkeypatch.setattr(search, "best_route", cap_breaks_other_spares)
    r = client.post("/api/routes/replace", json=body(rec, old))
    assert r.status_code == 200, r.text
    assert r.json()["place"]["id"] == spares[0]


def test_replace_pool_skips_the_replaced_places_brand():
    from dataclasses import replace as dc_replace
    from app import replace
    rows = [r for r in FixtureRepository(FIXTURE_PATH).places("osaka") if r.theme == "food"][:3]
    named = [dc_replace(r, name_ko=n, name_local="") for r, n in zip(rows, ("스키야 우메다점", "로컬 식당 미나미", "라멘 하나"))]
    old = dc_replace(rows[0], id="old", name_ko="스키야 난바점", name_local="")
    preferred, rest = replace.pool_order(named, [], old)
    assert [r.name_ko for r in preferred] == ["로컬 식당 미나미", "라멘 하나"] and [r.name_ko for r in rest] == ["스키야 우메다점"]


def test_replace_penalty_follows_the_recs_candidate_themes_not_the_request(client, svc, monkeypatch):
    # 요청 테마는 하나여도 다른 테마의 꼭 갈 곳이 후보에 있으면 추천(route_for)처럼 벌점을 쓴다
    rec, themes = recommend(client, svc, seed=SEED, themes=["sight"], must_visit=["pl_fx_13"])  # 구로몬 시장(food)
    seen = []
    real = search.best_route

    def spy(*a, **kw):
        seen.append(kw.get("same_theme_penalty", 0.0))
        return real(*a, **kw)

    monkeypatch.setattr(search, "best_route", spy)
    old = next(i for i in rec["result"]["order"] if themes[i] == "sight")
    r = client.post("/api/routes/replace", json=body(rec, old))
    assert r.status_code == 200, r.text
    assert set(seen) == {pipeline.SAME_THEME_PENALTY}
