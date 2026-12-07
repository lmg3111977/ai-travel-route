"""S2b expire_cache 시험: 30일 캐시 재조회 대상, 핀 좌표 만료, 끝 기준 검사. DB·구글 없음."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "scripts"))

import expire_cache as ec  # noqa: E402

NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)


def days_ago(n):
    return NOW - timedelta(days=n)


def test_refresh_targets_before_30_days():
    rows = [{"google_place_id": "A", "fetched_at": days_ago(1)},
            {"google_place_id": "B", "fetched_at": days_ago(28)},
            {"google_place_id": "C", "fetched_at": days_ago(31)}]
    t = ec.refresh_targets(rows, NOW)
    assert [r["google_place_id"] for r in t["refresh"]] == ["B", "C"]   # 27일 넘으면 재조회
    assert [r["google_place_id"] for r in t["overdue"]] == ["C"]        # 30일 넘으면 실패 시 삭제


def test_pin_expiry_after_30_days_only_rows_with_pin():
    rows = [{"name_norm": "a", "has_pin": True, "retrieved_at": days_ago(31)},
            {"name_norm": "b", "has_pin": True, "retrieved_at": days_ago(5)},
            {"name_norm": "c", "has_pin": False, "retrieved_at": days_ago(40)}]
    assert [r["name_norm"] for r in ec.pin_expiry_targets(rows, NOW)] == ["a"]


def test_end_checks_pass_and_fail():
    ok = ec.end_checks({"searched_with_pin": 0, "expired_pins": 0, "gallery_with_geom": 0,
                        "cache_over_30d": 0, "google_cache_without_cache": 0})
    assert all(line.startswith("PASS") for line in ok)
    assert any("재적재" in line for line in ok)   # 재적재가 핀을 되살리지 않는지(ON CONFLICT DO NOTHING) 정적 검사
    bad = ec.end_checks({"searched_with_pin": 2, "expired_pins": 0, "gallery_with_geom": 1,
                         "cache_over_30d": 0, "google_cache_without_cache": 0})
    assert sum(line.startswith("FAIL") for line in bad) == 2


def test_reimport_sql_never_revives_pins():
    assert ec.reimport_keeps_nulls()


class FakeClient:
    def __init__(self, gone=()):
        self.gone, self.calls = set(gone), []

    def get_location(self, pid):
        self.calls.append(pid)
        if pid in self.gone:
            raise ec.PlacesError(404, "NOT_FOUND")
        return (34.0, 135.0)


def test_refresh_uses_details_and_drops_missing():
    targets = {"refresh": [{"google_place_id": "B", "fetched_at": days_ago(28)},
                           {"google_place_id": "C", "fetched_at": days_ago(31)}],
               "overdue": [{"google_place_id": "C", "fetched_at": days_ago(31)}]}
    client = FakeClient(gone={"C"})
    updates, deletes = ec.refresh(client, targets, limit=10)
    assert updates == [("B", 34.0, 135.0)] and deletes == ["C"]


def test_refresh_respects_limit_and_deletes_unrefreshed_overdue():
    targets = {"refresh": [{"google_place_id": "C", "fetched_at": days_ago(31)},
                           {"google_place_id": "D", "fetched_at": days_ago(32)}],
               "overdue": [{"google_place_id": "C", "fetched_at": days_ago(31)},
                           {"google_place_id": "D", "fetched_at": days_ago(32)}]}
    client = FakeClient()
    updates, deletes = ec.refresh(client, targets, limit=1)
    assert client.calls == ["C"] and updates == [("C", 34.0, 135.0)] and deletes == ["D"]


def test_sample_dry_run(capsys):
    ec.main(["--dry-run", "--sample"])
    out = capsys.readouterr().out
    assert "[가짜 입력]" in out and "Place Details Essentials 1" in out and "FAIL" in out


def test_refresh_stops_on_quota_but_still_deletes_overdue():
    class QuotaClient(FakeClient):
        def get_location(self, pid):
            self.calls.append(pid)
            if pid == "C":
                raise ec.PlacesError(429, "RESOURCE_EXHAUSTED")
            return (34.0, 135.0)

    targets = {"refresh": [{"google_place_id": "B", "fetched_at": days_ago(28)},
                           {"google_place_id": "C", "fetched_at": days_ago(31)},
                           {"google_place_id": "D", "fetched_at": days_ago(32)}],
               "overdue": [{"google_place_id": "C", "fetched_at": days_ago(31)},
                           {"google_place_id": "D", "fetched_at": days_ago(32)}]}
    client = QuotaClient()
    updates, deletes = ec.refresh(client, targets, limit=10)
    assert client.calls == ["B", "C"] and updates == [("B", 34.0, 135.0)] and deletes == ["C", "D"]
