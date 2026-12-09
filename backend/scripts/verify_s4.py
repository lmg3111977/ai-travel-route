"""S4 끝 기준 확인(배포 후): 조건 3세트 × 3회, 각 실행이 done까지 걸린 시간·휴무 위반 수·전철 추정 구간의 추정 배지·링크.

  로컬 가짜(무료): python -X utf8 scripts/verify_s4.py --fixture
      → http://localhost:8000(uvicorn을 --env-file 없이 띄운 가짜 백엔드)에 9회. --fixture = 휴무 정보도 서버와 같은 fixture에서
  배포 주소(유료, 민규 승인 후): python -X utf8 scripts/verify_s4.py --base-url https://api-368650278995.asia-northeast1.run.app --cold
      → 실행마다 실제 Claude 1~2회(서비스 일일 상한 DAILY_REC_CAP에 1회씩 셈)·Routes 도보 최대 7회(D-068부터 businessStatus 없음).
        --cold: 마지막(9번째) 실행 전에 15분 쉰다(Cloud Run 인스턴스가 내려간 뒤의 콜드 실행, 5_구현계획 "S4에 추가").

기준(5_구현계획 S4): 9회 모두 60초 안에 done, 휴무 위반 0, 전철 추정(transit_est) 구간은 모두 "추정"(estimated) + 대중교통 링크.
P3부터 수단은 거리가 아니라 비용으로 고르므로(1.2km를 넘어도 도보일 수 있음), 1.2km 넘는 도보 구간은 그 구간의 도보 추정 분이
전철 추정 분 + TIE_MIN(2분) 안인지 본다(서버와 같은 역 데이터로 계산).
휴무 검사용 closed_days와 역 데이터는 DATABASE_URL(환경변수 또는 backend/.env)이 있으면 DB에서 읽기만 하고, 없거나 --fixture면 fixture에서 읽는다.
경로의 장소가 휴무 정보에 없으면(서버와 출처가 다름) 그 실행은 실패다. 9회 합쳐 도보 구간이 있는데 구글 도보 폴리라인이
하나도 없으면(Routes 키·API 설정 문제 의심) 전체를 실패로 본다.
S5부터 배포 서버는 Turnstile 토큰을 요구한다. JOB_SECRET(환경변수 또는 backend/.env)이 있으면 X-Job-Secret 헤더로 보내
Turnstile만 건너뛴다(IP 속도 제한·일일 상한·구글 카운터는 그대로 셈). 없으면 배포 주소는 403.
헤더는 localhost·127.0.0.1과 배포 주소(https, DEPLOY_HOST)에만 보낸다. IP 상한은 UTC 정각마다 10회라, 실패 뒤 같은 시간대에 다시 돌리면 429가 난다.
키·DB 주소·비밀은 출력하지 않는다. 종료 코드 0 = 모두 통과.
"""
import argparse
import json
import sys
import time
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.contract import jst_today  # noqa: E402
from app.recommend import distance_m  # noqa: E402
from app import routing  # noqa: E402
from app.repo import FIXTURE_PATH, FixtureRepository  # noqa: E402
from measure_jaccard import env_value  # noqa: E402

DONE_LIMIT_S = 60
COLD_WAIT_MIN = 15
RUNS_PER_SET = 3
SETS = [
    dict(duration="full", start_point="namba", budget="mid", companion="friends",
         themes=["sight", "food", "cafe"], lesser_known="mid"),
    dict(duration="half", start_point="namba", budget="mid", companion="solo",
         themes=["sight", "food", "cafe"], lesser_known="low"),
    dict(duration="full", start_point="umeda", budget="high", companion="couple",
         themes=["sight", "cafe"], lesser_known="high"),
]  # fixture(36곳)에서도 요일마다 후보 12곳 이상이 나오는 조합(반나절은 반경 3km라 테마 셋)


def parse_sse(lines: Iterable[str]) -> Iterable[dict]:
    """SSE 줄 → 이벤트 dict(data의 JSON). 빈 줄이 이벤트 끝."""
    data: list[str] = []
    for line in lines:
        if line == "":
            if data:
                yield json.loads("\n".join(data))
            data = []
        elif line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
    if data:
        yield json.loads("\n".join(data))


def long_walk_ok(a: tuple, b: tuple, stations) -> bool:
    """1.2km 넘는 도보 구간: 도보 추정 분 ≤ 전철 추정 분 + TIE_MIN(P3 동률 폭 안에서만 도보가 이길 수 있음)."""
    d = distance_m(a, b)
    t = routing.via_stations(routing.nearby_stations(a, stations), routing.nearby_stations(b, stations))
    return routing.walk_minutes(d) <= (t.minutes if t else routing.estimate_minutes(d)) + routing.TIE_MIN


def check_run(events: list[dict], start: dict, closed_days: dict[str, tuple | None], weekday: int,
              stations=()) -> dict:
    """한 실행의 검사 결과. closed_days: 장소 id → 휴무 요일(ISO) 또는 None(모름). stations: 서버와 같은 역 데이터.
    start: 출발점 기본값. P4부터 서버가 출발점을 고르므로 route 이벤트에 start가 있으면 그 좌표를 쓴다."""
    types = [e["type"] for e in events]
    route = next((e for e in events if e["type"] == "route"), None)
    start = (route or {}).get("start") or start
    pos = {"start": (start["lat"], start["lng"])} | {e["id"]: (e["lat"], e["lng"]) for e in events if e["type"] == "place"}
    order = route["order"] if route else []
    unknown = [pid for pid in order if pid not in closed_days]
    closed = [pid for pid in order if weekday in (closed_days.get(pid) or ())]
    transit, transit_bad, long_walk_bad, walk_poly = 0, [], [], 0
    for leg in route["legs"] if route else []:
        a, b, name = pos[leg["from"]], pos[leg["to"]], f'{leg["from"]}→{leg["to"]}'
        if leg["mode"] == "transit_est":
            transit += 1
            if not (leg["estimated"] and leg["maps_url"] and "travelmode=transit" in leg["maps_url"]):
                transit_bad.append(name)
            continue
        if leg["polyline"]:
            walk_poly += 1
        if distance_m(a, b) > routing.WALK_MAX_M and not long_walk_ok(a, b, stations):
            long_walk_bad.append(name)
    last = events[-1] if events else {}
    return {
        "done": bool(types) and types[-1] == "done", "fallback": bool(last.get("fallback")),
        "error": last.get("code") if last.get("type") == "error" else None,
        "places": len(order), "closed_violations": closed, "unknown_ids": unknown, "transit_legs": transit,
        "transit_missing": transit_bad, "long_walk_bad": long_walk_bad,
        "walk_polylines": walk_poly, "legs": len(route["legs"]) if route else 0,
    }


def run_once(stream: Callable[[dict], Iterable[str]], body: dict, start: dict,
             closed_days: dict, weekday: int, clock=time.monotonic, stations=()) -> dict:
    t0 = clock()
    try:  # 한 번의 네트워크·파싱 오류로 앞선 (유료) 실행 결과를 잃지 않게 그 실행만 실패로 적는다
        result = check_run(list(parse_sse(stream(body))), start, closed_days, weekday, stations)
    except Exception as e:
        result = check_run([], start, closed_days, weekday) | {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    result["seconds"] = round(clock() - t0, 2)
    result["ok"] = (result["done"] and result["seconds"] <= DONE_LIMIT_S and result["legs"] > 0
                    and not result["closed_violations"] and not result["unknown_ids"] and not result["transit_missing"]
                    and not result["long_walk_bad"])
    return result


def walk_polylines_missing(results: list[dict]) -> bool:
    """도보 구간이 있었는데 구글 도보 폴리라인이 9회 합쳐 0이면 True."""
    near = sum(r["legs"] - r["transit_legs"] for r in results)
    return near > 0 and sum(r["walk_polylines"] for r in results) == 0


def load_reference(force_fixture: bool = False) -> tuple[dict, list, str]:
    """(휴무 정보, 역 데이터, 출처). 서버와 같은 출처에서 읽기만 한다."""
    url = None if force_fixture else env_value("DATABASE_URL")
    if url:
        from app.repo import DbRepository
        repo, source = DbRepository(url), "db"
    else:
        repo, source = FixtureRepository(FIXTURE_PATH), "fixture"
    return {r.id: r.closed_days for r in repo.places("osaka")}, repo.stations("osaka"), source


DEPLOY_HOST = "api-368650278995.asia-northeast1.run.app"


def bypass_headers(base_url: str) -> dict[str, str]:
    u = urlsplit(base_url)
    local = u.hostname in ("localhost", "127.0.0.1")
    if not local and not (u.scheme == "https" and u.hostname == DEPLOY_HOST):
        print("[verify] 알 수 없는 호스트라 X-Job-Secret을 보내지 않음")  # 비밀은 로컬·배포 주소(https)에만 보낸다
        return {}
    secret = env_value("JOB_SECRET")
    return {"X-Job-Secret": secret} if secret else {}


def http_stream(base_url: str, timeout_s: float, client_headers: dict[str, str]) -> Callable[[dict], Iterable[str]]:
    import httpx2

    client = httpx2.Client(timeout=timeout_s, headers=client_headers)

    def stream(body: dict) -> Iterable[str]:
        with client.stream("POST", f"{base_url}/api/routes", json=body) as r:
            if r.status_code != 200:
                r.read()
                yield "data: " + json.dumps({"type": "error", "code": f"HTTP {r.status_code}", "hint": r.text[:200]})
                yield ""
                return
            yield from r.iter_lines()
    return stream


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--cold", action="store_true", help=f"마지막 실행 전에 {COLD_WAIT_MIN}분 쉰다")
    ap.add_argument("--cold-wait-min", type=float, default=COLD_WAIT_MIN)
    ap.add_argument("--trip-date", help="YYYY-MM-DD(기본 내일, JST)")
    ap.add_argument("--fixture", action="store_true", help="휴무 정보를 fixture에서(로컬 가짜 백엔드용)")
    args = ap.parse_args()

    import httpx2
    base = args.base_url.rstrip("/")
    city = next(c for c in httpx2.get(f"{base}/api/cities", timeout=30).json() if c["code"] == "osaka")
    closed_days, stations, source = load_reference(args.fixture)
    trip_date = args.trip_date or (jst_today() + timedelta(days=1)).isoformat()
    weekday = date.fromisoformat(trip_date).isoweekday()
    headers = bypass_headers(base)
    stream = http_stream(base, timeout_s=DONE_LIMIT_S + 30, client_headers=headers)
    print(f"대상 {base} · 여행 날짜 {trip_date}(ISO 요일 {weekday}) · 휴무 정보 {source} {len(closed_days)}곳 · Turnstile 우회 헤더 {'있음' if headers else '없음'}")

    runs = [(i, s) for i, s in enumerate(SETS) for _ in range(RUNS_PER_SET)]
    results = []
    for n, (set_i, cond) in enumerate(runs, 1):
        cold = args.cold and n == len(runs)
        if cold:
            print(f"콜드 실행 전 {args.cold_wait_min:g}분 쉬는 중…", flush=True)
            time.sleep(args.cold_wait_min * 60)
        body = dict(cond, trip_date=trip_date)
        r = run_once(stream, body, city["start_points"][cond["start_point"]], closed_days, weekday, stations=stations)
        r.update(n=n, set=set_i + 1, cold=cold)
        results.append(r)
        print(f'{n}회 세트{r["set"]}{" 콜드" if cold else ""}: {"통과" if r["ok"] else "실패"} · {r["seconds"]}초 · '
              f'장소 {r["places"]} · 휴무 위반 {len(r["closed_violations"])}{" · 휴무 정보 없는 장소 " + str(len(r["unknown_ids"])) if r["unknown_ids"] else ""} · 전철 추정 {r["transit_legs"]}구간'
              f'(배지·링크 빠짐 {len(r["transit_missing"])}) · 1.2km 넘는 도보 중 전철보다 2분 넘게 느림 {len(r["long_walk_bad"])} · 도보 폴리라인 {r["walk_polylines"]}/{r["legs"]}'
              f'{" · AI 대체" if r["fallback"] else ""}{" · 오류 " + str(r["error"]) if r["error"] else ""}', flush=True)

    no_walk = walk_polylines_missing(results)
    ok = all(r["ok"] for r in results) and not no_walk
    slowest = max(r["seconds"] for r in results)
    if no_walk:
        print("구글 도보 폴리라인이 한 번도 없음 — Routes 키·API 사용 설정 확인(실패로 봄)")
    print(f'결과: {"통과" if ok else "실패"} — {sum(r["ok"] for r in results)}/{len(results)}회 통과, 가장 느린 done {slowest}초, '
          f'휴무 위반 {sum(len(r["closed_violations"]) for r in results)}, '
          f'추정 배지·링크 빠진 구간 {sum(len(r["transit_missing"]) for r in results)}, '
          f'전철보다 2분 넘게 느린 긴 도보 {sum(len(r["long_walk_bad"]) for r in results)}, '
          f'AI 대체 {sum(r["fallback"] for r in results)}회')
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
