"""PS 입력 문장 읽기: 고정 20사례 키워드 규칙 · 채점 hints 구조 · A안 우선순위 · AI 없음 대체 · 파이프라인·바꾸기 반영.
가짜 LLM·fixture 장소만(네트워크·DB 없음)."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import llm, main, note_parser, pipeline, recommend, routing
from app.repo import FIXTURE_PATH, FixtureRepository
from tests.test_pipeline import ScriptLLM, prompt_aliases, req, run, services
from tests.test_routes import BODY, parse_sse

CASES = json.loads((Path(__file__).parent / "fixtures" / "note_cases.json").read_text(encoding="utf-8"))["cases"]
FIELDS = {"range_hint": None, "area_hint": None, "start_hint": None, "lodging_hint": None,
          "must_visit_names": [], "less_walking_hint": None}


# --- 키워드 규칙(후보 고르기 전) -------------------------------------------------

def test_fixture_has_twenty_cases():
    assert len(CASES) == 20 and len({c["id"] for c in CASES}) == 20


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_keyword_rules_on_fixed_cases(case):
    h = note_parser.parse(case["note"])
    got = {k: (list(v) if isinstance(v, tuple) else v) for k, v in vars(h).items()}
    assert got == {**FIELDS, **case["expect"]}


def test_no_note_reads_nothing():
    assert note_parser.parse(None) == note_parser.NoteHints() == note_parser.parse("")


def test_longer_area_alias_wins():
    assert note_parser.parse("신오사카역 근처").area_hint == "shin_osaka"
    assert note_parser.parse("오사카역 근처").area_hint == "umeda"


def test_ambiguous_cues_follow_controls():
    assert note_parser.parse("근처만 보다가 근교도 가고 싶어").range_hint is None  # near·far 둘 다
    assert note_parser.parse("걷는 건 좋아하는데 다리가 아파").less_walking_hint is None


@pytest.mark.parametrize("note,expected", [
    ("걷는 건 좋아하지 않아요", True), ("걷기 별로 안 힘들어요", False), ("걷는 걸 싫어해요", True),
    ("다리 아픈 엄마랑 가요", True), ("여기저기 걷기 싫어요", True)])
def test_walking_negation_and_variants(note, expected):
    assert note_parser.parse(note).less_walking_hint is expected


def test_loose_wide_words_need_a_movement_verb():
    assert note_parser.parse("여기저기 걷기 싫어요").range_hint is None
    assert note_parser.parse("여기저기 다니고 싶어요").range_hint == "far"


@pytest.mark.parametrize("note,names", [
    ("신세카이에서 꼭 먹고 싶어", ["신세카이"]), ("가족이랑 꼭 가고 싶어", []), ("한큐 백화점에 꼭 들르고 싶어요", []),
    ("海遊館 필수", ["海遊館"])])
def test_must_visit_strips_particles_and_generic_words(note, names):
    assert list(note_parser.parse(note).must_visit_names) == names


def test_summary_keeps_only_codes_and_counts():
    s = note_parser.parse("오사카성은 꼭 가고 싶어요, 걷기 싫어").summary()
    assert s == {"range": None, "area": "osaka_castle", "start": None, "lodging": None, "must_visit": 1,
                 "less_walking": True}
    assert "오사카성" not in json.dumps(s, ensure_ascii=False)


# --- A안 우선순위 ----------------------------------------------------------------

@pytest.mark.parametrize("control,hint,expected", [
    ("city", "near", "near"), ("city", "far", "far"), ("city", None, "city"),
    ("near", "far", "near"), ("far", "near", "far"), ("near", None, "near")])
def test_range_control_wins_unless_default(control, hint, expected):
    assert note_parser.effective_range(control, note_parser.NoteHints(range_hint=hint)) == expected


@pytest.mark.parametrize("note,start,expected", [
    ("난바 근처만 돌고 싶어요", "namba", "near"), ("난바 근처만 돌고 싶어요", "umeda", "city"),
    ("우메다 위주로 보고 싶어요", "namba", "city"), ("우메다 위주로 보고 싶어요", "umeda", "near"),
    ("숙소가 신사이바시라 그 근처 위주로", "namba", "city"), ("한 동네에서만 놀래요", "umeda", "near"),
    ("멀어도 괜찮아, 우메다도 가고 싶어", "namba", "far")])
def test_near_cue_about_another_area_does_not_shrink_around_start(note, start, expected):
    """near는 출발 지점 둘레 반경이라 다른 지역을 가리키면 쓰지 않는다(그 지역 중심은 P4)."""
    assert note_parser.effective_range("city", note_parser.parse(note), start) == expected


@pytest.mark.parametrize("control,kw,llm_hint,expected", [
    (False, None, None, False), (False, True, None, True), (False, None, True, True),
    (False, True, False, False),  # 채점 hints가 있으면 키워드보다 우선
    (False, False, None, False), (True, False, False, True), (True, None, None, True)])
def test_less_walking_control_wins_unless_default(control, kw, llm_hint, expected):
    assert note_parser.effective_less_walking(control, kw, llm_hint) is expected


# --- 채점 호출 hints 구조 ---------------------------------------------------------

def test_schema_without_note_is_unchanged_and_with_note_puts_hints_first():
    plain = llm.output_schema()
    assert "hints" not in plain["properties"] and plain["required"] == ["scores", "intros"]
    s = llm.output_schema(True)
    assert list(s["properties"]) == ["hints", "scores", "intros"] and s["required"] == ["hints", "scores", "intros"]
    h = s["properties"]["hints"]
    assert h["properties"]["start"]["enum"] == [*note_parser.AREAS, "none"]
    assert h["properties"]["less_walking"]["enum"] == ["yes", "no", "unknown"]
    assert h["additionalProperties"] is False


def test_wants_hints_only_with_note_block():
    r = req(note="걷기 싫어요 <user_note>")
    user = llm.build_user_prompt([], r)
    assert llm.wants_hints(user) and user.count("<user_note>") == 1  # note 안의 꺾쇠는 이스케이프
    assert not llm.wants_hints(llm.build_user_prompt([], req()))
    assert "hints" in llm.system_prompt(r) and "hints" not in llm.system_prompt(req())


@pytest.mark.parametrize("obj,start,walk", [
    ({"start": "namba", "less_walking": "yes"}, "namba", True),
    ({"start": "none", "less_walking": "no"}, None, False),
    ({"start": "tokyo", "less_walking": "maybe"}, None, None),
    ("bad", None, None)])
def test_parse_hints(obj, start, walk):
    assert llm.parse_hints(obj) == llm.LlmHints(start, walk)


def test_parser_captures_hints_object_before_scores_close():
    text = '{"hints": {"start": "umeda", "less_walking": "yes"}, "scores": [{"alias": "c01", "score": 3}], "intros": []}'
    parser = llm.ItemStreamParser("scores", "hints")
    seen_before_scores = None
    items = []
    for ch in text:
        items += parser.feed(ch)
        if parser.obj is not None and seen_before_scores is None:
            seen_before_scores = not items
    assert parser.obj == {"start": "umeda", "less_walking": "yes"} and seen_before_scores
    assert items == [{"alias": "c01", "score": 3}] and parser.closed


def test_prompt_fake_llm_answers_hints_first_only_with_note():
    user = llm.build_user_prompt([], req(note="난바에서 출발, 걷기 힘들어요"))
    ans = llm.PromptFakeLLM().answer(user)
    assert list(ans)[0] == "hints" and ans["hints"] == {"start": "namba", "less_walking": "yes"}
    assert "hints" not in llm.PromptFakeLLM().answer(llm.build_user_prompt([], req()))


# --- 파이프라인 반영 -------------------------------------------------------------

def hinted(less: str, start: str = "none"):
    """후보 전부 점수 5 + hints(맨 앞)."""
    def make(user):
        return json.dumps({"hints": {"start": start, "less_walking": less},
                           "scores": [{"alias": a, "score": 5} for a in prompt_aliases(user)], "intros": []})
    return make


def walk_over_cap(repo, rec):
    by_id = {p.id: p for p in repo.places("osaka")}
    start = recommend.start_point(rec["result"]["limits"]["start_point"], repo.cities()[0]).point  # P4: 고른 출발점
    order = rec["result"]["order"]
    pts = {"start": (start["lat"], start["lng"])} | {i: (by_id[i].lat, by_id[i].lng) for i in order}
    ch = routing.choice_table(pts, repo.stations("osaka"), *routing.walking(True))
    seq = ["start", *order]
    return [ch[(a, b)] for a, b in zip(seq, seq[1:]) if ch[(a, b)].mode == "walk"
            and ch[(a, b)].minutes > routing.LESS_WALK_CAP]


def test_range_cue_applies_only_when_control_is_default():
    repo = FixtureRepository(FIXTURE_PATH)
    ev = run(req(note="난바 근처만 돌고 싶어요"), services(repo=repo))
    assert ev[-1].type == "done"
    rec = repo.rec_logs[-1]
    assert rec["conditions"]["range"] == "city"  # 조건은 사용자가 보낸 값 그대로
    limits = rec["result"]["limits"]
    assert limits["range"] == "near" and limits["leg_cap"] in (15, 15 * recommend.LEG_CAP_RELAX)
    assert limits["radius_m"] in (recommend.radius_of(req(range="near")), recommend.RADIUS_M["full"])
    assert rec["meta"]["note_hints"]["applied"] == ["range"]

    ev = run(req(note="난바 근처만 돌고 싶어요", range="far"), services(repo=repo))
    rec = repo.rec_logs[-1]
    assert "range" not in rec["result"]["limits"] and rec["result"]["limits"]["radius_m"] is None
    assert rec["meta"]["note_hints"]["applied"] == []


def test_llm_hint_turns_on_less_walking_before_route():
    repo = FixtureRepository(FIXTURE_PATH)
    r = req(note="조용한 곳 좋아해요", seed=2)  # 키워드 단서 없음 → hints만으로
    ev = run(r, services(ScriptLLM([hinted("yes", "umeda")]), repo=repo))
    assert ev[-1].type == "done" and not ev[-1].fallback
    rec = repo.rec_logs[-1]
    assert rec["result"]["limits"]["less_walking"] is True
    hints = rec["meta"]["note_hints"]
    assert (hints["llm_start"], hints["llm_less_walking"], hints["applied"]) == ("umeda", True, ["less_walking"])
    assert walk_over_cap(repo, rec) == []


def test_llm_hint_overrides_keyword_but_not_control():
    repo = FixtureRepository(FIXTURE_PATH)
    run(req(note="걷기 싫어요"), services(ScriptLLM([hinted("no")]), repo=repo))
    rec = repo.rec_logs[-1]
    assert "less_walking" not in rec["result"]["limits"]  # hints "no" > 키워드 True → 컨트롤 값(False) 그대로
    assert rec["meta"]["note_hints"]["less_walking"] is True and rec["meta"]["note_hints"]["llm_less_walking"] is False

    run(req(note="걷는 거 좋아해요", less_walking=True), services(ScriptLLM([hinted("no")]), repo=repo))
    rec = repo.rec_logs[-1]
    assert "less_walking" not in rec["result"]["limits"] and rec["meta"]["note_hints"]["applied"] == []


def test_ai_fallback_uses_keyword_rules():
    repo = FixtureRepository(FIXTURE_PATH)
    r = req(note="다리가 아파서 많이 못 걸어요", seed=3)
    ev = run(r, services(ScriptLLM([RuntimeError("down")]), repo=repo))
    assert ev[-1].type == "done" and ev[-1].fallback
    rec = repo.rec_logs[-1]
    assert rec["result"]["limits"]["less_walking"] is True and rec["meta"]["note_hints"]["llm_less_walking"] is None
    assert walk_over_cap(repo, rec) == []


def test_invalid_attempt_hints_are_dropped_on_fallback():
    repo = FixtureRepository(FIXTURE_PATH)
    bad = json.dumps({"hints": {"start": "none", "less_walking": "yes"}, "scores": [], "intros": []})
    ev = run(req(note="조용한 곳 좋아해요"), services(ScriptLLM([bad, bad]), repo=repo))
    assert ev[-1].fallback
    rec = repo.rec_logs[-1]
    assert "less_walking" not in rec["result"]["limits"] and rec["meta"]["note_hints"]["applied"] == []


def test_note_without_cues_keeps_controls_and_rec_log_has_no_note_text():
    repo = FixtureRepository(FIXTURE_PATH)
    note = "오사카성은 꼭 가고 싶어요"
    run(req(note=note), services(repo=repo))
    rec = repo.rec_logs[-1]
    assert set(rec["result"]["limits"]) == {"radius_m", "leg_cap", "relaxed", "start_point"}
    dumped = json.dumps(rec, ensure_ascii=False, default=str)
    assert note not in dumped
    # P4: 꼭 갈 곳은 루트에 들어가 장소 자체(id·소개)는 result에 남지만, 문장의 이름은 meta·conditions에 남지 않는다(개수만)
    assert "오사카성" not in json.dumps({k: rec[k] for k in ("meta", "conditions")}, ensure_ascii=False)
    assert rec["meta"]["note_hints"]["must_visit"] == 1 and rec["meta"]["must_visit"]["matched"] == 1


def test_no_note_rec_log_is_same_as_before_ps():
    repo = FixtureRepository(FIXTURE_PATH)
    run(req(), services(repo=repo))
    rec = repo.rec_logs[-1]
    assert "note_hints" not in rec["meta"] and "must_visit" not in rec["meta"]
    assert set(rec["result"]["limits"]) == {"radius_m", "leg_cap", "relaxed", "start_point"}  # P4: 고른 출발점 코드


# --- 바꾸기가 유효 조건을 따른다 ---------------------------------------------------

@pytest.fixture
def client_svc():
    svc = pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=llm.PromptFakeLLM(), model=llm.MODELS["haiku"],
                            walker=routing.FakeWalkRouter())
    main.app.dependency_overrides[main.get_services] = lambda: svc
    yield TestClient(main.app), svc
    main.app.dependency_overrides.pop(main.get_services, None)


def test_replace_follows_sentence_range_and_less_walking(client_svc):
    client, svc = client_svc
    events = parse_sse(client.post("/api/routes", json={**BODY, "seed": 1,
                                                       "note": "난바 근처만, 걷기 싫어요"}).text)
    assert events[-1][0] == "done"
    rec = svc.repo.rec_logs[-1]
    limits = rec["result"]["limits"]
    assert limits["range"] == "near" and limits["less_walking"] is True
    for rid in rec["result"]["order"][:2]:
        r = client.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": rid,
                                                     "kept_ids": rec["result"]["order"], "exclude_ids": []})
        if r.status_code == 409:
            continue
        assert r.status_code == 200, r.text
        new = {**rec, "result": {**rec["result"], "order": r.json()["route"]["order"]}}
        assert walk_over_cap(svc.repo, new) == []
        assert all(lg["minutes"] <= limits["leg_cap"] or lg["estimated"] is False for lg in r.json()["route"]["legs"])
