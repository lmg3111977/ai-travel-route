"""S2b expire_cache 시험: 30일 캐시 재조회 대상, 핀 좌표 만료, 끝 기준 검사. DB·구글 없음."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "scripts"))

import expire_cache as ec  # noqa: E402
from app import guard, jobs  # noqa: E402

NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)


def days_ago(n):
    return NOW - timedelta(days=n)


def test_refresh_targets_before_30_days():
    rows = [{"google_place_id": "A", "fetched_at": days_ago(19)},
            {"google_place_id": "B", "fetched_at": days_ago(21)},
            {"google_place_id": "C", "fetched_at": days_ago(31)}]
    t = ec.refresh_targets(rows, NOW)
    assert [r["google_place_id"] for r in t["refresh"]] == ["B", "C"]   # 20일 넘으면 재조회(D-085 [제안])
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
    assert any("재적재" in line for line in ok)   # 재적재가 핀을 되살리지 않는지(기존 행은 빈 unit_code만 채움) 정적 검사
    bad = ec.end_checks({"searched_with_pin": 2, "expired_pins": 0, "gallery_with_geom": 1,
                         "cache_over_30d": 0, "google_cache_without_cache": 0})
    assert sum(line.startswith("FAIL") for line in bad) == 2


def test_reimport_sql_never_revives_pins():
    assert ec.reimport_keeps_nulls()


class FakeStore:
    """jobs.JobStore 가짜: 캐시 행만 들고 있고 DB는 없다."""

    def __init__(self, cache):
        self.cache, self.updates, self.deletes = list(cache), [], []

    def now(self):
        return NOW

    def wake(self):
        return 1

    def null_expired_pins(self):
        return 0

    def cache_rows(self):
        return list(self.cache)

    def missing_place_ids(self):
        return []

    def upsert_cache(self, gid, lat, lng):
        self.updates.append((gid, lat, lng))

    def delete_cache(self, gids):
        self.deletes += list(gids)

    def purge_rate_limit(self, before):
        return 0

    def purge_rec_log(self, before):
        return 0


class FakeLocator:
    def __init__(self, gone=()):
        self.gone, self.calls = set(gone), []

    async def get_location(self, pid):
        self.calls.append(pid)
        if pid in self.gone:
            raise jobs.LocationError(404, "NOT_FOUND")
        return 34.0, 135.0


def test_apply_runs_daily_job_with_counters_and_used_first():
    """반영 모드는 매일 작업(run_daily)을 그대로 부른다: 구글 카운터에 잡고, 추천에 쓰는 장소만 재조회."""
    store = FakeStore([{"google_place_id": "B", "fetched_at": days_ago(28)},
                       {"google_place_id": "C", "fetched_at": days_ago(31)},
                       {"google_place_id": "U", "fetched_at": days_ago(31), "used": False}])
    loc, lim = FakeLocator(gone={"B"}), guard.MemoryLimiter()
    out = ec.apply(store, loc, lim, place_cap=150)
    assert loc.calls == ["C", "B"]                          # 만료 임박 순, 추천에 안 쓰는 U는 부르지 않음
    assert store.updates == [("C", 34.0, 135.0)] and store.deletes == ["B", "U"]
    assert out["refreshed"] == 1 and out["deleted"] == 2 and out["stopped"] is None
    assert lim.count("google:place", guard.la_day_start(NOW)) == 2


def test_apply_respects_limit_and_google_counter():
    store = FakeStore([{"google_place_id": g, "fetched_at": days_ago(28)} for g in ("A", "B", "C")])
    lim = guard.MemoryLimiter()
    assert lim.take("google:place", guard.la_day_start(NOW), 149, 150)   # 사용자 요청이 이미 149건 씀
    loc = FakeLocator()
    out = ec.apply(store, loc, lim, place_cap=150, limit=2)
    assert loc.calls == ["A"] and out["stopped"] == "google_cap"


def test_apply_without_key_reports_no_locator_but_deletes_overdue():
    store = FakeStore([{"google_place_id": "C", "fetched_at": days_ago(31)}])
    out = ec.apply(store, None, guard.MemoryLimiter(), place_cap=150)
    assert out["stopped"] == "no_locator" and store.deletes == ["C"]


def test_sample_dry_run(capsys):
    ec.main(["--dry-run", "--sample"])
    out = capsys.readouterr().out
    assert "[가짜 입력]" in out and "Place Details Essentials 1" in out and "FAIL" in out


def test_plan_counts_same_queue_as_daily_job(capsys):
    """계획의 예상 호출 수는 매일 작업과 같은 대기열: 캐시 없는 장소 포함, 추천에 안 쓰는 캐시 제외."""
    cache = [{"google_place_id": "B", "fetched_at": days_ago(28)},
             {"google_place_id": "U", "fetched_at": days_ago(31), "used": False}]
    t = ec.refresh_targets(cache, NOW)
    missing = [{"google_place_id": "M1"}, {"google_place_id": "M2"}]
    assert jobs.refresh_queue(t, missing) == ["M1", "M2", "B"]
    ec.print_plan(t, missing, [], limit=20)
    out = capsys.readouterr().out
    assert "Place Details Essentials 3(최대" in out
    ec.print_plan(t, missing, [], limit=2)
    assert "Place Details Essentials 2(최대" in capsys.readouterr().out


def test_apply_checks_reported_places_like_daily_job():
    """반영 모드도 매일 작업처럼 신고 장소 영업 확인을 한다(확인 없이 rec_log만 정리하면 신고가 사라짐)."""
    class Store(FakeStore):
        checks = []

        def report_targets(self):
            return [{"place_id": "pl_a", "google_place_id": "ga", "recheck": False, "rec_at": None}]

        def save_check(self, place_id, outcome, active):
            self.checks.append((place_id, outcome, active))

    class Checker:
        async def check(self, gid):
            return "CLOSED_PERMANENTLY"

    store = Store([])
    out = ec.apply(store, None, guard.MemoryLimiter(), place_cap=150, checker=Checker())
    assert store.checks == [("pl_a", "deactivated", False)] and out["status_checked"] == 1


def test_apply_without_checker_is_failure():
    assert ec.failed({"stopped": None, "overdue_dropped": 0, "missing_left": 0, "status_stopped": "no_checker"})
    assert not ec.failed({"stopped": None, "overdue_dropped": 0, "missing_left": 0, "status_stopped": None})


def test_reimport_check_works_without_shapely():
    # requirements-dev를 다시 깔지 않은 venv(shapely·pyshp 없음)에서도 expire_cache 끝 기준 검사가 돌아야 한다
    import subprocess

    code = ("import sys; sys.modules['shapely'] = None; sys.modules['shapefile'] = None; "
            f"sys.path.insert(0, {str(BACKEND / 'scripts')!r}); "
            "import expire_cache as ec; assert ec.reimport_keeps_nulls()")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=BACKEND)
    assert r.returncode == 0, r.stderr[-500:]
