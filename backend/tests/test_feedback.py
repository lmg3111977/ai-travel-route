"""L7 POST /api/feedback: 결과 화면 좋아요·아쉬워요·장소 신고. rec_id·종류·place_id·사유만 저장(개인정보·자유 글·IP 없음)."""
import re
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import guard, llm, main, pipeline, repo as repo_mod, routing
from app.repo import FIXTURE_PATH, FixtureRepository
from app.status import FakeStatusChecker
from tests.test_ingest import BACKEND
from tests.test_routes import BODY, parse_sse


@pytest.fixture
def svc():
    return pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=llm.PromptFakeLLM(), model=llm.MODELS["haiku"],
                             status=FakeStatusChecker(), walker=routing.FakeWalkRouter())


@pytest.fixture
def client(svc):
    main.app.dependency_overrides[main.get_services] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.pop(main.get_services, None)


def recommend(client, svc) -> dict:
    events = parse_sse(client.post("/api/routes", json=BODY).text)
    assert events[-1][0] == "done"
    return svc.repo.rec_logs[-1]


def test_like_is_saved_with_rec_id_and_kind_only(client, svc):
    rec = recommend(client, svc)
    r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "like"})
    assert r.status_code == 204, r.text
    rows = svc.repo.feedback_rows()
    assert len(rows) == 1
    assert set(rows[0]) == {"rec_id", "kind", "place_id", "reason", "created_at"}
    assert rows[0]["rec_id"] == rec["id"] and rows[0]["kind"] == "like" and rows[0]["place_id"] is None


def test_second_vote_on_same_rec_replaces_the_first(client, svc):
    """같은 rec_id의 좋아요·아쉬워요는 한 표: 나중 표가 앞 표를 바꾼다(마음을 바꾼 경우)."""
    rec = recommend(client, svc)
    for kind in ("like", "like", "dislike"):
        assert client.post("/api/feedback", json={"rec_id": rec["id"], "kind": kind}).status_code == 204
    rows = svc.repo.feedback_rows()
    assert [(r["kind"], r["place_id"]) for r in rows] == [("dislike", None)]


def test_report_needs_a_place_of_that_rec_and_one_row_per_place(client, svc):
    rec = recommend(client, svc)
    pid = rec["result"]["order"][0]
    for reason in ("closed", "intro"):
        r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "report", "place_id": pid, "reason": reason})
        assert r.status_code == 204, r.text
    client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "like"})
    rows = sorted(svc.repo.feedback_rows(), key=lambda r: r["kind"])
    assert [(r["kind"], r["place_id"], r["reason"]) for r in rows] == [("like", None, None), ("report", pid, "intro")]


def test_report_may_name_a_place_swapped_in_later(client, svc):
    """바꾸기로 들어온 장소도 그 rec의 후보(candidate_ids)라 신고할 수 있다."""
    rec = recommend(client, svc)
    spare = next(c for c in rec["candidate_ids"] if c not in rec["result"]["order"])
    r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "report", "place_id": spare, "reason": "other"})
    assert r.status_code == 204


def test_report_of_a_place_outside_the_rec_is_422(client, svc):
    rec = recommend(client, svc)
    r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "report", "place_id": "pl_not_in_rec",
                                           "reason": "closed"})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST"
    assert svc.repo.feedback_rows() == []


def test_unknown_rec_is_404(client, svc):
    r = client.post("/api/feedback", json={"rec_id": str(uuid.uuid4()), "kind": "like"})
    assert r.status_code == 404 and r.json()["code"] == "REC_NOT_FOUND"


@pytest.mark.parametrize("patch", [
    {"kind": "love"},
    {"kind": "report"},                                   # 신고는 장소·사유가 있어야
    {"kind": "report", "place_id": "pl_fx_01"},            # 사유 없음
    {"kind": "report", "place_id": "pl_fx_01", "reason": "ugly"},
    {"kind": "like", "place_id": "pl_fx_01"},              # 좋아요에 장소 없음
    {"kind": "like", "reason": "closed"},
    {"kind": "like", "note": "자유 글"},                   # 모르는 필드(자유 글)는 받지 않는다
    {"rec_id": "not-a-uuid"},
])
def test_invalid_feedback_is_422(client, svc, patch):
    r = client.post("/api/feedback", json={"rec_id": str(uuid.uuid4()), "kind": "like", **patch})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST"
    if "note" in patch:  # 모르는 필드는 조건 화면 칸 이름('하고 싶은 것')이 아니라 요청 형식으로 안내
        assert r.json()["hint"] == "다시 확인할 항목: 요청 형식"


def test_feedback_rate_limit_uses_its_own_key(client, svc):
    g = guard.Guard(limiter=guard.MemoryLimiter(), ip_cap=1, feedback_ip_cap=2)
    main.app.dependency_overrides[main.get_guard] = lambda: g
    rec = recommend(client, svc)  # 추천 IP 몫(1)을 다 씀
    for _ in range(2):
        assert client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "like"}).status_code == 204
    r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "like"})
    assert r.status_code == 429 and r.json()["code"] == "RATE_LIMITED"
    hour = guard.hour_start(datetime.now(timezone.utc))
    ip = guard.ip_key(guard.client_ip(None, "testclient"), g.ip_hash_key)
    assert g.limiter.count(ip, hour) == 1 and g.limiter.count("feedback:" + ip, hour) == 2


def test_rate_limit_is_checked_before_the_rec_lookup(client, svc):
    g = guard.Guard(limiter=guard.MemoryLimiter(), feedback_ip_cap=0)
    main.app.dependency_overrides[main.get_guard] = lambda: g
    r = client.post("/api/feedback", json={"rec_id": str(uuid.uuid4()), "kind": "like"})
    assert r.status_code == 429


def test_storage_failure_is_503(client, svc, monkeypatch):
    rec = recommend(client, svc)

    def boom(_fb):
        raise RuntimeError("db down")
    monkeypatch.setattr(svc.repo, "save_feedback", boom)
    r = client.post("/api/feedback", json={"rec_id": rec["id"], "kind": "like"})
    assert r.status_code == 503 and r.json()["code"] == "INTERNAL"


def test_fixture_keeps_only_feedback_of_kept_recs(svc):
    """DB 없는 서버: 메모리 rec 보관 수를 넘어 밀려난 rec의 의견도 같이 버린다(메모리가 계속 늘지 않게)."""
    repo = svc.repo
    now = datetime.now(timezone.utc)
    ids = [str(uuid.uuid4()) for _ in range(repo_mod.FIXTURE_REC_KEEP + 1)]
    for i in ids:
        repo.save_rec_log({"id": i, "status": "done", "created_at": now, "candidate_ids": [], "picked_ids": [],
                           "result": {"order": []}})
        repo.save_feedback({"rec_id": i, "kind": "like", "place_id": None, "reason": None, "created_at": now})
    assert len(repo.feedback_rows()) == repo_mod.FIXTURE_REC_KEEP
    assert ids[0] not in {r["rec_id"] for r in repo.feedback_rows()}


# ---------- DB 문장·스키마 ----------

def test_db_upserts_match_the_partial_unique_indexes():
    sql = (BACKEND / "migrations" / "0003_feedback.sql").read_text(encoding="utf-8")
    assert re.search(r"CREATE UNIQUE INDEX IF NOT EXISTS feedback_vote_once ON feedback \(rec_id\)\s+"
                     r"WHERE kind IN \('like', 'dislike'\)", sql)
    assert re.search(r"CREATE UNIQUE INDEX IF NOT EXISTS feedback_report_once ON feedback \(rec_id, place_id\)\s+"
                     r"WHERE kind = 'report'", sql)
    assert "ON DELETE CASCADE" in sql  # rec_log 30일 정리와 같이 지워진다
    assert "ALTER TABLE feedback ENABLE ROW LEVEL SECURITY" in sql
    assert "ON CONFLICT (rec_id) WHERE kind IN ('like', 'dislike')" in repo_mod.UPSERT_VOTE_SQL
    assert "ON CONFLICT (rec_id, place_id) WHERE kind = 'report'" in repo_mod.UPSERT_REPORT_SQL
    for col in ("ip", "note", "text", "user_agent"):  # 개인정보·자유 글 열이 없다
        assert not re.search(rf"^\s+{col}\b", sql, re.M)


def test_db_rec_lookup_reads_ids_of_done_recs_only():
    assert "status = 'done'" in repo_mod.REC_IDS_SQL
    assert "candidate_ids" in repo_mod.REC_IDS_SQL and "picked_ids" in repo_mod.REC_IDS_SQL
