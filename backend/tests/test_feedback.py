"""L7 POST /api/feedback: 결과 화면 별점(0.5~5, 반 개 단위)·장소 신고. rec_id·종류·별점·place_id·사유와
'그 밖의 문제' 신고의 글(note, 300자까지)만 저장(IP·브라우저 정보 없음)."""
import re
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import guard, llm, main, pipeline, repo as repo_mod, routing
from app.repo import FIXTURE_PATH, FixtureRepository
from tests.test_ingest import BACKEND
from tests.test_routes import BODY, parse_sse


@pytest.fixture
def svc():
    return pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=llm.PromptFakeLLM(), model=llm.MODELS["haiku"],
                             walker=routing.FakeWalkRouter())


@pytest.fixture
def client(svc):
    main.app.dependency_overrides[main.get_services] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.pop(main.get_services, None)


def recommend(client, svc) -> dict:
    events = parse_sse(client.post("/api/routes", json=BODY).text)
    assert events[-1][0] == "done"
    return svc.repo.rec_logs[-1]


def rate(client, rec_id, stars):
    return client.post("/api/feedback", json={"rec_id": rec_id, "kind": "rating", "stars": stars})


def test_rating_is_saved_with_rec_id_kind_and_stars_only(client, svc):
    rec = recommend(client, svc)
    r = rate(client, rec["id"], 4.5)
    assert r.status_code == 204, r.text
    rows = svc.repo.feedback_rows()
    assert len(rows) == 1
    assert set(rows[0]) == {"rec_id", "kind", "stars", "place_id", "reason", "note", "created_at"}
    assert (rows[0]["rec_id"], rows[0]["kind"], rows[0]["stars"], rows[0]["place_id"]) == (rec["id"], "rating", 4.5, None)


def test_first_rating_of_a_rec_is_kept(client, svc):
    """별점은 rec마다 한 번: 제출 뒤에는 바꿀 수 없다(다시 보내도 204, 첫 값 유지)."""
    rec = recommend(client, svc)
    for stars in (2, 5, 0.5):
        assert rate(client, rec["id"], stars).status_code == 204
    rows = svc.repo.feedback_rows()
    assert [(r["kind"], r["stars"]) for r in rows] == [("rating", 2)]


def test_report_needs_a_place_of_that_rec_and_one_row_per_place(client, svc):
    rec = recommend(client, svc)
    pid = rec["result"]["order"][0]
    for reason in ("location", "intro"):
        r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "report", "place_id": pid, "reason": reason})
        assert r.status_code == 204, r.text
    rate(client, rec["id"], 3)
    rows = sorted(svc.repo.feedback_rows(), key=lambda r: r["kind"])
    assert [(r["kind"], r["place_id"], r["reason"]) for r in rows] == [("rating", None, None), ("report", pid, "intro")]
    assert rows[1]["stars"] is None


def test_closed_report_is_not_overwritten_by_a_later_reason(client, svc):
    """D-068: 폐업 신고(closed)는 매일 작업의 영업 확인 계기라 같은 rec·장소의 나중 사유가 덮어쓰지 않는다."""
    rec = recommend(client, svc)
    pid = rec["result"]["order"][0]
    for reason in ("closed", "intro"):
        r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "report", "place_id": pid, "reason": reason})
        assert r.status_code == 204, r.text
    assert [(r["place_id"], r["reason"]) for r in svc.repo.feedback_rows()] == [(pid, "closed")]
    from app import repo
    assert "WHERE feedback.reason <> 'closed'" in " ".join(repo.UPSERT_REPORT_SQL.split())


def test_report_may_name_a_place_swapped_in_later(client, svc):
    """바꾸기로 들어온 장소도 그 rec의 후보(candidate_ids)라 신고할 수 있다."""
    rec = recommend(client, svc)
    spare = next(c for c in rec["candidate_ids"] if c not in rec["result"]["order"])
    r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "report", "place_id": spare, "reason": "other"})
    assert r.status_code == 204


def report(client, rec_id, place_id, reason, **extra):
    return client.post("/api/feedback", json={"rec_id": rec_id, "kind": "report", "place_id": place_id,
                                              "reason": reason, **extra})


def test_other_report_saves_the_users_note_trimmed(client, svc):
    """'그 밖의 문제'를 고르면 글을 함께 보낼 수 있다(앞뒤 공백은 지우고, 빈 글은 없음으로)."""
    rec = recommend(client, svc)
    a, b = rec["result"]["order"][:2]
    assert report(client, rec["id"], a, "other", note="  영업시간이 바뀌었어요 \n").status_code == 204
    assert report(client, rec["id"], b, "other", note="   ").status_code == 204
    rows = {r["place_id"]: r for r in svc.repo.feedback_rows()}
    assert rows[a]["note"] == "영업시간이 바뀌었어요" and rows[b]["note"] is None


def test_later_report_replaces_the_note_too(client, svc):
    rec = recommend(client, svc)
    pid = rec["result"]["order"][0]
    report(client, rec["id"], pid, "other", note="첫 글")
    report(client, rec["id"], pid, "closed")
    [row] = svc.repo.feedback_rows()
    assert (row["reason"], row["note"]) == ("closed", None)


def test_note_up_to_300_chars(client, svc):
    rec = recommend(client, svc)
    pid = rec["result"]["order"][0]
    assert report(client, rec["id"], pid, "other", note="가" * 300).status_code == 204
    r = report(client, rec["id"], pid, "other", note="가" * 301)
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST"


def comment(client, rec_id, note):
    return client.post("/api/feedback", json={"rec_id": rec_id, "kind": "comment", "note": note})


def test_comment_is_saved_trimmed_and_the_first_one_is_kept(client, svc):
    rec = recommend(client, svc)
    assert comment(client, rec["id"], "  길이 \n너무 멀어요 ").status_code == 204
    assert comment(client, rec["id"], "두 번째 글").status_code == 204
    [row] = svc.repo.feedback_rows()
    assert (row["kind"], row["note"], row["stars"], row["place_id"]) == ("comment", "길이 너무 멀어요", None, None)


def test_comment_is_separate_from_the_rating(client, svc):
    rec = recommend(client, svc)
    rate(client, rec["id"], 2)
    comment(client, rec["id"], "아쉬워요")
    assert sorted(r["kind"] for r in svc.repo.feedback_rows()) == ["comment", "rating"]


def test_comment_up_to_500_chars_and_needs_a_note(client, svc):
    rec = recommend(client, svc)
    assert comment(client, rec["id"], "가" * 501).status_code == 422
    assert comment(client, rec["id"], "   ").status_code == 422  # 정리하면 빈 글
    assert client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "comment"}).status_code == 422
    assert client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "comment", "note": "글", "stars": 2}).status_code == 422
    assert client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "rating", "stars": 2, "note": "글"}).status_code == 422
    assert svc.repo.feedback_rows() == []
    assert comment(client, rec["id"], "가" * 500).status_code == 204


def test_report_note_is_still_limited_to_300_even_though_comments_take_500(client, svc):
    rec = recommend(client, svc)
    pid = rec["result"]["order"][0]
    assert report(client, rec["id"], pid, "other", note="가" * 301).status_code == 422


def test_report_of_a_place_outside_the_rec_is_422(client, svc):
    rec = recommend(client, svc)
    r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "report", "place_id": "pl_not_in_rec",
                                           "reason": "closed"})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST"
    assert svc.repo.feedback_rows() == []


def test_unknown_rec_is_404(client, svc):
    r = rate(client, str(uuid.uuid4()), 3)
    assert r.status_code == 404 and r.json()["code"] == "REC_NOT_FOUND"


@pytest.mark.parametrize("patch", [
    {"kind": "like"},                                     # 옛 좋아요·아쉬워요는 더 받지 않는다
    {"kind": "dislike"},
    {"stars": None},                                      # 별점에 별 수가 있어야
    {"stars": 0}, {"stars": 5.5}, {"stars": 3.3}, {"stars": "4"},  # 0.5~5, 반 개 단위, 숫자만
    {"kind": "report"},                                   # 신고는 장소·사유가 있어야
    {"kind": "report", "stars": None, "place_id": "pl_fx_01"},  # 사유 없음
    {"kind": "report", "stars": None, "place_id": "pl_fx_01", "reason": "ugly"},
    {"kind": "report", "place_id": "pl_fx_01", "reason": "closed"},  # 신고에 별점 없음
    {"place_id": "pl_fx_01"},                             # 별점에 장소 없음
    {"reason": "closed"},
    {"note": "별점에 글"},                                # 글은 '그 밖의 문제' 신고에만
    {"kind": "report", "stars": None, "place_id": "pl_fx_01", "reason": "closed", "note": "사유가 다름"},
    {"kind": "report", "stars": None, "place_id": "pl_fx_01", "reason": "other", "note": 3},
    {"memo": "자유 글"},                                  # 모르는 필드는 받지 않는다
    {"rec_id": "not-a-uuid"},
])
def test_invalid_feedback_is_422(client, svc, patch):
    r = client.post("/api/feedback", json={"rec_id": str(uuid.uuid4()), "kind": "rating", "stars": 4, **patch})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST"
    if "memo" in patch:  # 모르는 필드는 조건 화면 칸 이름('하고 싶은 것')이 아니라 요청 형식으로 안내
        assert r.json()["hint"] == "다시 확인할 항목: 요청 형식"


def test_feedback_rate_limit_uses_its_own_key(client, svc):
    g = guard.Guard(limiter=guard.MemoryLimiter(), ip_cap=1, feedback_ip_cap=2)
    main.app.dependency_overrides[main.get_guard] = lambda: g
    rec = recommend(client, svc)  # 추천 IP 몫(1)을 다 씀
    for _ in range(2):
        assert rate(client, rec["id"], 4).status_code == 204
    r = rate(client, rec["id"], 4)
    assert r.status_code == 429 and r.json()["code"] == "RATE_LIMITED"
    hour = guard.hour_start(datetime.now(timezone.utc))
    ip = guard.ip_key(guard.client_ip(None, "testclient"), g.ip_hash_key)
    assert g.limiter.count(ip, hour) == 1 and g.limiter.count("feedback:" + ip, hour) == 2


def test_rate_limit_is_checked_before_the_rec_lookup(client, svc):
    g = guard.Guard(limiter=guard.MemoryLimiter(), feedback_ip_cap=0)
    main.app.dependency_overrides[main.get_guard] = lambda: g
    r = rate(client, str(uuid.uuid4()), 4)
    assert r.status_code == 429


def test_storage_failure_is_503(client, svc, monkeypatch):
    rec = recommend(client, svc)

    def boom(_fb):
        raise RuntimeError("db down")
    monkeypatch.setattr(svc.repo, "save_feedback", boom)
    r = rate(client, rec["id"], 4)
    assert r.status_code == 503 and r.json()["code"] == "INTERNAL"


def test_fixture_keeps_only_feedback_of_kept_recs(svc):
    """DB 없는 서버: 메모리 rec 보관 수를 넘어 밀려난 rec의 의견도 같이 버린다(메모리가 계속 늘지 않게)."""
    repo = svc.repo
    now = datetime.now(timezone.utc)
    ids = [str(uuid.uuid4()) for _ in range(repo_mod.FIXTURE_REC_KEEP + 1)]
    for i in ids:
        repo.save_rec_log({"id": i, "status": "done", "created_at": now, "candidate_ids": [], "picked_ids": [],
                           "result": {"order": []}})
        repo.save_feedback({"rec_id": i, "kind": "rating", "stars": 4, "place_id": None, "reason": None,
                            "created_at": now})
    assert len(repo.feedback_rows()) == repo_mod.FIXTURE_REC_KEEP
    assert ids[0] not in {r["rec_id"] for r in repo.feedback_rows()}


# ---------- DB 문장·스키마 ----------

def test_db_upserts_match_the_partial_unique_indexes():
    sql = (BACKEND / "migrations" / "0003_feedback.sql").read_text(encoding="utf-8")
    sql4 = (BACKEND / "migrations" / "0004_feedback_stars.sql").read_text(encoding="utf-8")
    assert re.search(r"CREATE UNIQUE INDEX IF NOT EXISTS feedback_rating_once ON feedback \(rec_id\)\s+"
                     r"WHERE kind = 'rating'", sql4)
    assert "DROP INDEX IF EXISTS feedback_vote_once" in sql4
    assert re.search(r"CREATE UNIQUE INDEX IF NOT EXISTS feedback_report_once ON feedback \(rec_id, place_id\)\s+"
                     r"WHERE kind = 'report'", sql)
    assert "ON DELETE CASCADE" in sql  # rec_log 30일 정리와 같이 지워진다
    assert "ALTER TABLE feedback ENABLE ROW LEVEL SECURITY" in sql
    assert "ON CONFLICT (rec_id) WHERE kind = 'rating'\nDO NOTHING" in repo_mod.INSERT_RATING_SQL  # 첫 별점 유지
    assert "ON CONFLICT (rec_id, place_id) WHERE kind = 'report'" in repo_mod.UPSERT_REPORT_SQL
    sql7 = (BACKEND / "migrations" / "0007_feedback_comment.sql").read_text(encoding="utf-8")
    assert re.search(r"CREATE UNIQUE INDEX IF NOT EXISTS feedback_comment_once ON feedback \(rec_id\)\s+WHERE kind = 'comment'", sql7)
    assert "ON CONFLICT (rec_id) WHERE kind = 'comment'\nDO NOTHING" in repo_mod.INSERT_COMMENT_SQL  # 첫 글 유지
    assert "BETWEEN 1 AND (CASE WHEN kind = 'comment' THEN 500 ELSE 300 END)" in sql7
    for col in ("ip", "note", "text", "user_agent"):  # 개인정보·자유 글 열이 없다
        assert not re.search(rf"^\s+{col}\b", sql + sql4, re.M)


def test_db_rec_lookup_reads_ids_of_done_recs_only():
    assert "status = 'done'" in repo_mod.REC_IDS_SQL
    assert "candidate_ids" in repo_mod.REC_IDS_SQL and "picked_ids" in repo_mod.REC_IDS_SQL
