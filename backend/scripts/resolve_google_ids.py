"""구글 place_id·위치(30일 캐시) 받기 — S2b 앞부분(D-038·A-2·D-040).

  python -X utf8 scripts/resolve_google_ids.py --phase gallery --dry-run --offline   → DB·구글 없이 할 일·예상 호출 수
  python -X utf8 scripts/resolve_google_ids.py --phase gallery [--limit 590]          → 갤러리(내 지도) 장소
  python -X utf8 scripts/match_places.py                                               → 짝짓기·병합
  python -X utf8 scripts/resolve_google_ids.py --phase others [--limit 590]           → 그 밖의 장소
  python -X utf8 scripts/resolve_google_ids.py --phase gallery --review                → 수동 확인(1시간 상자)
  python -X utf8 scripts/resolve_google_ids.py --city all --phase gallery --dry-run     → 전국 갤러리(기본 --city osaka)

도시(--city, D-087): 갤러리 핀의 도시는 DB에서 정한다 — mymaps_row.unit_code → region_unit 주 권역 → region.hub_city.
  --city all(갤러리 단계만)은 모든 도시, --city <c>는 그 도시 핀만. 주 권역 없는 대기·수동 핀은 건너뛰고 수만 출력한다.
  이름표(seed/mymaps_names.csv)·수동 확인 CSV(seed/mymaps_manual.csv)는 전국 한 파일이다. 이름표에 없는 핀은 건너뛴다.
  새 갤러리 장소의 active: 서비스 중인 도시(city.active)의 링 b(근교 B) 단위면 false, 그 밖은 true(설계 14.4).
  theme은 넣지 않는다 — 보강(enrich_places) 전에는 추천 질의(p.theme IS NOT NULL)에 안 나온다.

갤러리 장소: Text Search Pro(id·displayName·location), 핀은 locationBias 힌트. 핀과 구글 위치가 100m 안이고
  이름이 맞으면 place(origin=mymaps, geom NULL, coord_source=google_cache) + place_geo_cache.
  100m 초과·이름 다름·결과 없음·애매하면 match_status='manual'로 두고 후보를 seed/mymaps_manual.csv에 적는다.
  검색이 끝난 행(짝·수동 모두)의 핀 lat·lng는 NULL. displayName은 짝 확인에만 쓰고 저장하지 않는다.
  수동 결정(decision 열: accept | reject | 다른 place_id)은 다음 --phase gallery 실행 때 반영한다
  (Place Details Essentials, 실행마다 --details-limit 기본 50건까지, 남은 결정은 다음 실행).
그 밖의 장소(D-086): 모두 Text Search Pro(id·displayName·location)로 이름·거리를 확인한다.
  geom 없음 → 도시 bbox 안(locationRestriction)에서 이름 맞는 후보 → place_id + 캐시.
  geom 있음 → geom 둘레 500m 원을 우선(locationBias), geom에서 200m 안 + 이름 맞는 후보 → place_id만(위치는 버림).
  이름 맞는 후보가 여럿이고 점수가 비슷하면(체인 다른 지점 등) 받지 않는다.
  검색어: name_ja(쉼표·장음 부호가 있는 로마자 꼬리는 뗌), 없으면 name_en(languageCode=en).
  처리 순서: 위키보이지 관광 → 위키보이지 음식·카페 → Overture, 같은 묶음 안에서는 geom 없는 행 먼저.
  못 찾음·애매·병합 보류 행은 seed/<도시 접두어>google_unresolved.csv에 적고 다음 실행에서 건너뛴다(--retry-unresolved로 다시).
  받은 place_id를 이미 다른 장소가 갖고 있으면 같은 구글 장소 → 이름이 비슷하면 병합(match_places 규칙), 아니면 보류 기록.
쿼터: SearchText 하루 600(SKU 무관, 2026-12-11 150에서 올림), Text Search Pro 월 무료 5,000. --limit(기본 590, 최대 600)만큼만 부르고, 이미 끝난 행은 건너뛰어 나눠 돌린다.
  --limit은 한 번 실행 기준이다. 같은 날 다시 돌리면 사용량 CSV의 오늘(태평양 시간) 누계를 빼 남은 수(600 − 오늘 부른 수)만큼만 준다.
월 가드: Pro 호출마다 seed/google_pro_usage.csv(날짜·도시·호출 수만, 날짜·도시당 한 줄)에 바로 더한다(강제 종료돼도 남는다).
  이번 달(태평양 시간) 누계 + 이번 실행이 4,800(월 무료 5,000의 안전 여유)을 넘으면 남은 만큼만 부르고,
  남은 게 0이면 구글을 부르지 않고 멈춘다. 달이 바뀌면 누계는 0부터. 메인 폴더에서만 돌리고, 끝나면 이 CSV를 커밋한다.
오류: 검색 한 행의 400은 그 행만 unresolved(others, 사유 error)·manual(gallery, 사유 error)로 적고 계속한다.
  키 오류 400(API_KEY_INVALID 등)·연속 3번째 400·404·401·403·429·네트워크 오류(그 밖의 코드 포함)는 실행을 멈춘다.
  행 오류는 다음 성공(또는 실행 끝)에서 적으므로, 연속 3번째로 멈추면 앞 두 행도 적지 않아 다음 실행에서 다시 찾는다.
키: GOOGLE_MAPS_SERVER_KEY(환경변수 또는 backend/.env). 키는 헤더로만 보내고 출력하지 않는다.
"""
import argparse
import csv
import json
import os
import re
import time
from datetime import date, datetime
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from ingest_common import (BACKEND, CITIES, CITY, OSAKA_BBOX, distance_m, env_value, get_city, has_japanese, in_bbox,
                           place_id, print_stats)
from name_match import name_score

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{pid}"
MASK_PRO = "places.id,places.displayName,places.location"  # Text Search Pro
MASK_DETAILS = "id,location"                               # Place Details Essentials
SKU = {MASK_PRO: "search_pro"}
PRO_MONTHLY_FREE = 5000  # Text Search Pro 월 무료(developers.google.com/maps/billing-and-pricing/pricing)

DAILY_SEARCH_QUOTA = 600   # 구글 콘솔 SearchTextRequestPerDayPerProject(2026-12-11 150 → 600, 대체됨: 150)
DEFAULT_LIMIT = 590        # [조정] 쿼터보다 10 낮게: 같은 날 다른 SearchText 호출(수동 확인 등)의 여유
MONTHLY_PRO_GUARD = 4800   # [조정] Pro 월 무료 5,000보다 200 낮게 멈춘다(콘솔 집계 지연·다른 곳 호출 여유). 넘으면 $32/1,000건
USAGE_CSV = BACKEND / "seed" / "google_pro_usage.csv"
USAGE_FIELDS = ["date", "city", "pro_calls"]
BILLING_TZ = ZoneInfo("America/Los_Angeles")  # 구글 쿼터·결제 월 기준(태평양 시간)
MATCH_M = 100          # 핀 ↔ 구글 위치 허용 거리(D-038)
BIAS_RADIUS_M = 500    # 핀·geom 둘레 검색 힌트 반경
OTHER_MATCH_M = 200    # [조정] geom ↔ 구글 위치 허용 거리(D-086). 큰 관광지는 점이 입구·중심으로 어긋나 갤러리보다 넓게, 옆 가게는 이름으로 거른다
NAME_OK = 60           # [조정] 이름 점수 이상이면 같은 이름으로 본다
AMBIGUOUS_GAP = 10     # [조정] 이름 맞는 다른 후보가 1등과 이 점수 차 안이면 애매(체인 다른 지점 등) → 받지 않음
GALLERY_PAGE = 5
OTHER_PAGE = 5

NAMES_CSV = BACKEND / "seed" / "mymaps_names.csv"    # 전국 한 파일(D-087)
MANUAL_CSV = BACKEND / "seed" / "mymaps_manual.csv"
DETAILS_LIMIT = 50  # [제안] 수동 반영 Place Details 실행당 상한(매일 작업이 구글 위치 하루 150 중 80을 쓴다)
MANUAL_FIELDS = ["map_id", "layer", "name_norm", "candidate_place_id", "reason", "distance_m", "decision"]
UNRESOLVED_FIELDS = ["place_id", "reason", "candidate_place_id", "tried_on"]
REVIEW_SECONDS = 3600  # 수동 확인 1시간 상자
PLACE_ID_RE = re.compile(r"[A-Za-z0-9_-]{10,}")


# ---------- 구글 Places API (New) ----------

class PlacesError(RuntimeError):
    def __init__(self, code: int, status: str = ""):
        super().__init__(f"Places API 오류 {code} {status}".strip())
        self.code, self.status = code, status


MAX_ROW_ERRORS = 3  # 행 오류가 이만큼 연속이면 행 문제가 아니라 요청 전체 문제(필드 마스크 등)로 보고 멈춘다


def row_error(e: PlacesError, streak: int) -> bool:
    """검색의 400(검색어 문제)만 그 행만의 오류. 키 오류(구글은 400 API_KEY_INVALID로 답함)·연속 오류·
    그 밖의 코드(searchText 주소는 하나라 404도 요청 전체 문제)는 실행을 멈춘다. streak = 바로 앞까지 연속 오류 수."""
    return e.code == 400 and "API key" not in e.status and "API_KEY" not in e.status and streak < MAX_ROW_ERRORS - 1


def stop_held(labels):
    """보류한 앞 행 오류를 적지 않고 멈출 때 알린다(같은 행들에서 매번 멈추면 손으로 고칠 수 있게)."""
    if labels:
        print(f"[resolve] 보류한 앞 행 오류 {len(labels)}건은 기록하지 않음(다음 실행에서 다시): {', '.join(labels)}")


def urllib_transport(method, url, headers, body):
    req = urllib.request.Request(url, data=body.encode("utf-8") if body else None, method=method,
                                 headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        status = ""
        try:
            err = json.load(e).get("error") or {}
            reasons = " ".join(str(d.get("reason") or "") for d in err.get("details") or [] if isinstance(d, dict))
            # 구글 메시지엔 키가 없다. reason(API_KEY_INVALID 등)은 row_error가 키 오류를 가르는 데 쓴다
            status = f"{err.get('status') or ''} {str(err.get('message') or '')[:200]} {reasons}".strip()
        except (ValueError, AttributeError):
            pass
        raise PlacesError(e.code, status) from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise PlacesError(0, f"NETWORK {getattr(e, 'reason', e)}") from None


class PlacesClient:
    def __init__(self, api_key: str, transport=urllib_transport, on_call=None):
        self._key = api_key
        self._transport = transport
        self._on_call = on_call  # sku → 호출 직전 알림(사용량 기록용)
        self.calls: dict[str, int] = {}

    def __repr__(self):
        return f"PlacesClient(calls={self.calls})"

    def _count(self, sku):
        self.calls[sku] = self.calls.get(sku, 0) + 1
        if self._on_call:
            self._on_call(sku)

    def _headers(self, mask):
        return {"Content-Type": "application/json", "X-Goog-Api-Key": self._key, "X-Goog-FieldMask": mask}

    def search(self, text, mask, *, bias=None, restriction=None, page_size=1, language="ja"):
        body = {"textQuery": text, "pageSize": page_size, "languageCode": language, "regionCode": "JP"}
        if bias:
            body["locationBias"] = bias
        if restriction:
            body["locationRestriction"] = restriction
        self._count(SKU[mask])
        data = self._transport("POST", SEARCH_URL, self._headers(mask), json.dumps(body, ensure_ascii=False))
        return data.get("places", [])

    def get_location(self, pid):
        """30일 캐시 재조회·수동 확정용. Place Details Essentials(id·location)."""
        self._count("details_essentials")
        data = self._transport("GET", DETAILS_URL.format(pid=pid), self._headers(MASK_DETAILS), None)
        loc = data["location"]
        return loc["latitude"], loc["longitude"]


def circle(lat, lng, radius_m):
    return {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": float(radius_m)}}


def bbox_rect(b=OSAKA_BBOX):
    return {"rectangle": {"low": {"latitude": b["min_lat"], "longitude": b["min_lng"]},
                          "high": {"latitude": b["max_lat"], "longitude": b["max_lng"]}}}


def _loc(p):
    loc = p.get("location") or {}
    return loc.get("latitude"), loc.get("longitude")


def _display(p):
    return (p.get("displayName") or {}).get("text")


# ---------- 판정(순수 함수) ----------

def _scored(point, our_names, results):
    """결과마다 (장소, lat, lng, point와 거리 m 또는 None, 이름 점수). 판정 뒤 버린다."""
    out = []
    for p in results:
        lat, lng = _loc(p)
        dist = (distance_m(point[0], point[1], lat, lng)
                if point and point[0] is not None and lat is not None else None)
        out.append((p, lat, lng, dist, name_score(our_names, [_display(p)])))
    return out


def judge_gallery(pin, our_names, results):
    """반환: status(matched|manual)·reason·google_place_id·lat·lng(캐시용)·distance_m. displayName은 담지 않는다."""
    out = {"status": "manual", "reason": "no_result", "google_place_id": None,
           "lat": None, "lng": None, "distance_m": None}
    if not results:
        return out
    scored = _scored(pin, our_names, results)
    top, lat, lng, dist, score = scored[0]
    out.update(google_place_id=top["id"], lat=lat, lng=lng,
               distance_m=None if dist is None else round(dist, 1))
    if dist is None:
        out["reason"] = "no_pin"
    elif dist > MATCH_M:
        out["reason"] = "far"
    elif score < NAME_OK:
        out["reason"] = "name"
    elif any(d is not None and d <= MATCH_M and s >= NAME_OK and s >= score and p["id"] != top["id"]
             for p, _, _, d, s in scored[1:]):
        out["reason"] = "ambiguous"
    else:
        out.update(status="matched", reason="ok")
    return out


def _pick(fits, out):
    """fits: 위치·이름을 통과한 후보. 1등과 AMBIGUOUS_GAP 안의 다른 장소가 있으면 애매로 받지 않는다."""
    fits = sorted(fits, key=lambda s: -s[4])
    best = fits[0]
    out["candidate_place_id"] = best[0]["id"]
    if any(s[0]["id"] != best[0]["id"] and s[4] >= best[4] - AMBIGUOUS_GAP for s in fits[1:]):
        out["reason"] = "ambiguous"
    else:
        out.update(google_place_id=best[0]["id"], lat=best[1], lng=best[2], reason="ok")
    return out


def _miss(reason, scored):
    return {"google_place_id": None, "lat": None, "lng": None, "reason": reason,
            "candidate_place_id": scored[0][0]["id"] if scored else None}


def judge_other(our_names, results, bbox=OSAKA_BBOX):
    """geom 없는 장소: 도시 bbox 안 + 이름이 맞는 후보 하나일 때만. 반환에 displayName은 없다."""
    scored = _scored(None, our_names, results)
    inside = [s for s in scored if in_bbox(s[1], s[2], bbox)]
    fits = [s for s in inside if s[4] >= NAME_OK]
    if not fits:
        return _miss("name" if inside else ("out_of_bbox" if scored else "no_result"), scored)
    return _pick(fits, _miss("ok", scored))


def judge_geom(point, our_names, results, max_m=OTHER_MATCH_M):
    """geom 있는 장소: point에서 max_m 안 + 이름이 맞는 후보 하나일 때만(D-086). 1등 결과라도 다른 이름이면 받지 않는다."""
    scored = _scored(point, our_names, results)
    near = [s for s in scored if s[3] is not None and s[3] <= max_m]
    fits = [s for s in near if s[4] >= NAME_OK]
    if not fits:
        return _miss("name" if near else ("far" if scored else "no_result"), scored)
    return _pick(fits, _miss("ok", scored))


# 쉼표 뒤, 또는 장음 부호·하이픈이 있는 로마자 꼬리('松本城 Matsumoto-jō', '富山城, Toyama-jō')
_TAIL = re.compile(r"^(.*?[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff々〆ヶ])([\s,，、(（]+)([A-Za-z\u00c0-\u024f'’.\-\s)）]+)$")


def strip_romaji_tail(name):
    """일본어 이름 끝의 로마자 병기를 뗀다. '珈琲館 KOBE'처럼 쉼표·장음 부호·하이픈이 없는 영문은 이름 일부로 보고 둔다."""
    m = _TAIL.match(name or "")
    if not m:
        return name
    head, sep, tail = m.groups()
    if re.search(r"[,，、]", sep) or re.search(r"[\u00c0-\u024f\-]", tail):
        return head.strip()
    return name


def search_query(name_ja, name_en):
    """반환 (검색어, languageCode). name_ja 우선, 없으면 영어 이름은 en으로."""
    if name_ja:
        return strip_romaji_tail(name_ja), "ja"
    if name_en:
        return name_en, "ja" if has_japanese(name_en) else "en"
    return None, None


def other_group(place):
    """처리 순서 묶음: 0 위키보이지 관광 → 1 위키보이지 음식·카페 → 2 Overture → 3 그 밖."""
    if place.get("origin") == "wikivoyage":
        return 1 if place.get("theme") in ("food", "cafe") else 0
    return 2 if place.get("origin") == "overture" else 3


def order_others(places):
    """묶음 순서, 같은 묶음 안에서는 geom 없는 행 먼저, 그다음 id."""
    return sorted(places, key=lambda p: (other_group(p), p["lat"] is not None, p["id"]))


def place_active(live: bool, ring: str) -> bool:
    """새 갤러리 장소의 active: 서비스 중인 도시의 근교 B(링 b)만 꺼 둔다(설계 14.4)."""
    return not (live and ring == "b")


def gallery_place_row(names, decision, pin=None):
    """pin: 핀 행(city·unit_code·live·ring — GALLERY_SQL·MANUAL_ROWS_SQL 조인 값)."""
    pin = pin or {"city": CITY, "unit_code": None, "live": False, "ring": "core"}
    gid = decision["google_place_id"]
    return {"id": place_id("mm", gid), "city": pin["city"], "name_ja": names.get("name_ja") or None,
            "name_en": names.get("name_en") or None, "coord_source": "google_cache", "origin": "mymaps",
            "is_community_pick": True, "lesser_known": False, "google_place_id": gid,
            "unit_code": pin["unit_code"], "active": place_active(pin["live"], pin["ring"])}


def mymaps_update(row, decision, place_id=None):
    return {"map_id": row["map_id"], "layer": row["layer"], "name_norm": row["name_norm"],
            "match_status": decision["status"], "place_id": place_id, "lat": None, "lng": None}


def manual_candidate(row, decision):
    d = decision.get("distance_m")
    return {"map_id": row["map_id"], "layer": row["layer"], "name_norm": row["name_norm"],
            "candidate_place_id": decision.get("google_place_id") or "", "reason": decision["reason"],
            "distance_m": "" if d is None else str(round(d)), "decision": ""}


def decision_place_id(c):
    """수동 결정 → 쓸 place_id, 'reject', 또는 None(아직 안 정함)."""
    d = (c.get("decision") or "").strip()
    if not d:
        return None
    if d == "reject":
        return "reject"
    if d == "accept":
        return c.get("candidate_place_id") or None
    return d


def billing_today():
    return datetime.now(BILLING_TZ).date()


def _load_usage(path=None):
    path = Path(path or USAGE_CSV)  # 기본값은 부를 때 읽는다(시험에서 USAGE_CSV를 바꿔 끼울 수 있게)
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def pro_used_this_month(path=None, today=None):
    """기록 파일에서 today가 속한 달(태평양 시간)의 Text Search Pro 호출 수 합."""
    month = (today or billing_today()).strftime("%Y-%m")
    return sum(int(r["pro_calls"]) for r in _load_usage(path) if r["date"].startswith(month))


def pro_used_today(path=None, today=None):
    """오늘(태평양 시간, 쿼터 초기화 기준) 모든 도시의 Text Search Pro 호출 수 합. SearchText는 모두 Pro다(D-086)."""
    day = (today or billing_today()).isoformat()
    return sum(int(r["pro_calls"]) for r in _load_usage(path) if r["date"] == day)


def run_limit(limit, path=None, today=None):
    """이번 실행 상한: min(limit, 하루 쿼터 − 오늘 누계, 4,800 − 이번 달 누계), 0 미만이면 0."""
    if limit > DAILY_SEARCH_QUOTA:
        raise ValueError(f"--limit은 SearchText 하루 쿼터 {DAILY_SEARCH_QUOTA} 이하여야 합니다.")
    return max(0, min(limit, DAILY_SEARCH_QUOTA - pro_used_today(path, today),
                      MONTHLY_PRO_GUARD - pro_used_this_month(path, today)))


def record_pro_usage(city, calls, path=None, today=None):
    """Pro 호출 수를 (날짜, 도시) 줄에 더한다(없으면 줄 추가). 날짜·도시·수만, 구글 데이터는 없다.
    임시 파일에 쓴 뒤 바꿔 끼워, 쓰다 멈춰도 기존 기록이 깨지지 않는다."""
    if calls <= 0:
        return
    path = Path(path or USAGE_CSV)
    day = (today or billing_today()).isoformat()
    rows = _load_usage(path)
    row = next((r for r in rows if r["date"] == day and r["city"] == city), None)
    if row:
        row["pro_calls"] = str(int(row["pro_calls"]) + calls)
    else:
        rows.append({"date": day, "city": city, "pro_calls": str(calls)})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=USAGE_FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def plan(gallery, others, phase, limit=DEFAULT_LIMIT):
    """others는 order_others 순서로 받는다. 모든 검색이 Text Search Pro 한 건씩이다(D-086)."""
    if limit > DAILY_SEARCH_QUOTA:
        raise ValueError(f"--limit은 SearchText 하루 쿼터 {DAILY_SEARCH_QUOTA} 이하여야 합니다.")
    todo = gallery if phase == "gallery" else others
    out = {"gallery": [], "others": []}
    out[phase] = todo[:limit]
    out["calls"] = {"search_pro": len(out[phase])}
    out["left"] = len(todo) - len(out[phase])
    return out


# ---------- 파일 ----------

def load_names(path=NAMES_CSV):
    with Path(path).open(encoding="utf-8") as f:
        return {(r["map_id"], r["layer"], r["name_norm"]): r for r in csv.DictReader(f)}


def load_manual(path=MANUAL_CSV):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save_manual(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANUAL_FIELDS)
        w.writeheader()
        w.writerows(rows)


def _key(r):
    return (r["map_id"], r["layer"], r["name_norm"])


def upsert_manual(path, cand):
    rows = [r for r in load_manual(path) if _key(r) != _key(cand)]
    save_manual(path, rows + [cand])


def load_unresolved(path):
    """그 밖의 장소 중 못 찾음·애매·병합 보류로 기록된 행 {place.id: 행}. 우리 id와 구글 place_id만 담는다."""
    path = Path(path)
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {r["place_id"]: r for r in csv.DictReader(f)}


def _save_unresolved(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=UNRESOLVED_FIELDS)
        w.writeheader()
        w.writerows(rows.values())


def record_unresolved(path, pid, reason, candidate=None):
    rows = load_unresolved(path)
    rows[pid] = {"place_id": pid, "reason": reason, "candidate_place_id": candidate or "",
                 "tried_on": date.today().isoformat()}
    _save_unresolved(path, rows)


def clear_unresolved(path, pid):
    rows = load_unresolved(path)
    if rows.pop(pid, None) is not None:
        _save_unresolved(path, rows)


# ---------- DB ----------

# 대기 핀 + 그 핀의 도시(단위의 주 권역 거점)·서비스 여부·링(D-087). 주 권역이 없는 핀은 조인에서 빠진다(NO_UNIT_SQL로 셈).
GALLERY_SQL = """
SELECT m.map_id, m.layer, m.name_norm, m.name, m.lat, m.lng, m.unit_code, r.hub_city AS city, ci.active AS live, ru.ring
FROM mymaps_row m
JOIN region_unit ru ON ru.unit = m.unit_code AND ru.is_primary
JOIN region r ON r.code = ru.region
JOIN city ci ON ci.code = r.hub_city
WHERE m.match_status = 'pending' AND (%(city)s = 'all' OR r.hub_city = %(city)s)
ORDER BY r.round, r.code, m.layer, m.name_norm
"""
# 단위가 없거나(KML 단위 배정 전) 단위에 주 권역이 없는(load_regions 전) 대기·수동 핀 — GALLERY_SQL·MANUAL_ROWS_SQL에서 빠진다
NO_UNIT_SQL = """
SELECT count(*) FROM mymaps_row m
WHERE m.match_status IN ('pending', 'manual')
  AND NOT EXISTS (SELECT 1 FROM region_unit ru WHERE ru.unit = m.unit_code AND ru.is_primary)
"""


OTHERS_SQL = """
SELECT id, name_ja, name_en, origin, theme, ST_Y(geom::geometry) AS lat, ST_X(geom::geometry) AS lng FROM place
WHERE active AND city = %s AND google_place_id IS NULL AND NOT is_community_pick
"""
MANUAL_COLS = ("map_id", "layer", "name_norm", "name", "unit_code", "city", "live", "ring")
MANUAL_ROWS_SQL = """
SELECT m.map_id, m.layer, m.name_norm, m.name, m.unit_code, r.hub_city AS city, ci.active AS live, ru.ring
FROM mymaps_row m
JOIN region_unit ru ON ru.unit = m.unit_code AND ru.is_primary
JOIN region r ON r.code = ru.region
JOIN city ci ON ci.code = r.hub_city
WHERE m.match_status = 'manual' AND (%(city)s = 'all' OR r.hub_city = %(city)s)
"""
HOLDER_SQL = """
SELECT COALESCE(merged_into, id) FROM place WHERE google_place_id = %(gid)s OR id = %(id)s
ORDER BY (google_place_id = %(gid)s) DESC NULLS LAST LIMIT 1
"""
INSERT_GALLERY_SQL = """
INSERT INTO place (id, city, name_ja, name_en, geom, coord_source, origin, is_community_pick,
                   lesser_known, google_place_id, unit_code, active, updated_at)
VALUES (%(id)s, %(city)s, %(name_ja)s, %(name_en)s, NULL, %(coord_source)s, %(origin)s,
        %(is_community_pick)s, %(lesser_known)s, %(google_place_id)s, %(unit_code)s, %(active)s, now())
"""
# 이미 있는 장소가 같은 구글 장소면 갤러리 장소가 된다 → 위치는 구글 캐시만(D-038).
MARK_COMMUNITY_SQL = """
UPDATE place SET is_community_pick = true, lesser_known = false, geom = NULL,
       coord_source = 'google_cache', name_ja = COALESCE(name_ja, %(name_ja)s),
       name_en = COALESCE(name_en, %(name_en)s), unit_code = COALESCE(unit_code, %(unit_code)s), updated_at = now()
WHERE id = %(id)s
"""
UPSERT_CACHE_SQL = """
INSERT INTO place_geo_cache (google_place_id, lat, lng, fetched_at) VALUES (%(gid)s, %(lat)s, %(lng)s, now())
ON CONFLICT (google_place_id) DO UPDATE SET lat = EXCLUDED.lat, lng = EXCLUDED.lng, fetched_at = now()
"""
UPDATE_MYMAPS_SQL = """
UPDATE mymaps_row SET match_status = %(match_status)s, place_id = %(place_id)s, lat = NULL, lng = NULL
WHERE map_id = %(map_id)s AND layer = %(layer)s AND name_norm = %(name_norm)s
"""
SET_GID_SQL = """
UPDATE place SET google_place_id = %(gid)s,
       coord_source = CASE WHEN %(cache)s THEN 'google_cache' ELSE coord_source END, updated_at = now()
WHERE id = %(id)s
"""


def save_gallery_place(cur, names, decision, pin):
    """갤러리 장소를 만들거나(같은 구글 장소가 이미 있으면 그 장소를 갤러리 장소로 — active는 그대로) 캐시를 넣는다.
    반환 place id."""
    p = gallery_place_row(names, decision, pin)
    holder = cur.execute(HOLDER_SQL, {"gid": p["google_place_id"], "id": p["id"]}).fetchone()
    if holder:
        cur.execute(MARK_COMMUNITY_SQL, {**p, "id": holder[0]})
        pid = holder[0]
    else:
        cur.execute(INSERT_GALLERY_SQL, p)
        pid = p["id"]
    cur.execute(UPSERT_CACHE_SQL, {"gid": p["google_place_id"], "lat": decision["lat"], "lng": decision["lng"]})
    return pid


def run_gallery(conn, client, names, todo, manual_path, stats):
    """todo 행마다 city·unit_code·live·ring(GALLERY_SQL)이 있다 → 장소의 도시·active·핀 없을 때 검색 치우침."""
    held = []  # 연속 행 오류: 다음 성공·끝에서 수동 확인으로 적는다. 연속 MAX번째로 멈추면 적지 않아 pending 그대로

    def save(row, d):
        if d["status"] == "manual":  # CSV를 먼저(쓰기 실패 시 DB는 pending으로 남아 다음에 다시)
            upsert_manual(manual_path, manual_candidate(row, d))
        with conn.transaction(), conn.cursor() as cur:
            pid = save_gallery_place(cur, names.get(_key(row), {}), d, row) if d["status"] == "matched" else None
            cur.execute(UPDATE_MYMAPS_SQL, mymaps_update(row, d, pid))
        stats[d["status"]] = stats.get(d["status"], 0) + 1

    def flush():
        for r in held:
            save(r, {"status": "manual", "reason": "error", "google_place_id": None, "distance_m": None})
        held.clear()

    for row in todo:
        our = names.get(_key(row), {})
        query = our.get("name_ja") or row["name"]
        pin = (row["lat"], row["lng"])
        bias = (circle(row["lat"], row["lng"], BIAS_RADIUS_M) if row["lat"] is not None
                else bbox_rect(get_city(row["city"]).bbox))
        try:
            results = client.search(query, MASK_PRO, bias=bias, page_size=GALLERY_PAGE)
        except PlacesError as e:
            if not row_error(e, len(held)):
                stop_held([r["name_norm"] for r in held])
                raise
            print(f"[resolve] 이 행만 오류({e}) → 기록 보류(다음 성공·끝에서 수동 확인으로): {row['name_norm']}")
            held.append(row)
            continue
        d = judge_gallery(pin, [our.get("name_ja"), our.get("name_en"), row["name"]], results)
        del results  # displayName은 여기서 버린다
        flush()
        save(row, d)
    flush()


def apply_manual(conn, client, names, manual_path, details_limit=DETAILS_LIMIT, city="all"):
    """수동 결정 반영. accept·다른 place_id → Place Details Essentials로 위치 → 갤러리 장소.
    DB의 manual 행(도시 거르기는 MANUAL_ROWS_SQL)만 반영하고, 장소의 도시·active는 행마다 DB 조인 값으로 정한다.
    Place Details는 실행마다 details_limit건까지, 남은 결정은 다음 실행."""
    stats = {"accepted": 0, "rejected": 0, "undecided": 0}
    with conn.cursor() as cur:
        waiting = {tuple(r[:3]): dict(zip(MANUAL_COLS, r))
                   for r in cur.execute(MANUAL_ROWS_SQL, {"city": city}).fetchall()}
    manual = load_manual(manual_path)
    missing = len(set(waiting) - {_key(c) for c in manual})
    if missing:
        print(f"[resolve] 경고: DB의 manual {missing}건이 {Path(manual_path).name}에 없습니다(다른 폴더에서 실행했나 확인).")
    left = 0
    for c in manual:
        pin = waiting.get(_key(c))
        if pin is None:
            continue
        gid = decision_place_id(c)
        row = dict(zip(("map_id", "layer", "name_norm"), _key(c)))
        if gid is None:
            stats["undecided"] += 1
            continue
        if gid == "reject":
            with conn.transaction(), conn.cursor() as cur:
                cur.execute(UPDATE_MYMAPS_SQL, mymaps_update(row, {"status": "rejected"}))
            stats["rejected"] += 1
            continue
        if client.calls.get("details_essentials", 0) >= details_limit:
            left += 1
            continue
        try:
            lat, lng = client.get_location(gid)
        except PlacesError as e:
            if e.code != 404:
                raise
            print(f"[resolve] 수동 결정의 place_id를 구글에서 못 찾음(건너뜀, CSV 고치기): {c['name_norm']}")
            stats["undecided"] += 1
            continue
        d = {"status": "matched", "google_place_id": gid, "lat": lat, "lng": lng}
        with conn.transaction(), conn.cursor() as cur:
            pid = save_gallery_place(cur, names.get(_key(c), {}), d, pin)
            cur.execute(UPDATE_MYMAPS_SQL, mymaps_update(row, d, pid))
        stats["accepted"] += 1
    if left:
        print(f"[resolve] 수동 확정 Place Details 상한 {details_limit}건 도달 — 남은 {left}건은 다음 실행에서 반영.")
    return stats


def handle_same_google_place(cur, place, holder_id):
    """이미 다른 장소가 같은 place_id를 가짐 → 이름이 비슷하면 병합, 아니면 목록 출력."""
    import match_places as mp

    rows = mp.fetch_places(cur, [place["id"], holder_id])
    holder = next(r for r in rows if r["id"] == holder_id)
    score = name_score([place["name_ja"], place["name_en"]], [holder["name_ja"], holder["name_en"]])
    clash = any(len({r[k] for r in rows if r[k]}) > 1 for k in mp.EXTERNAL_IDS)
    if score >= mp.NEAR_MERGE and not clash:  # match_places 자동 병합과 같은 기준
        plan = mp.merge_ids(cur, [place["id"], holder_id])
        print(f"[resolve] 같은 구글 장소 병합: 남김 {plan['survivor']} ← {', '.join(plan['losers'])}")
        return "merged"
    print(f"[resolve] 같은 구글 장소지만 자동 병합 안 함(수동 확인): {place['id']} ↔ {holder_id} "
          f"(이름 점수 {score:.0f}{', 외부 ID 충돌' if clash else ''})")
    return "conflict"


def unresolved_path(city=CITY):
    return get_city(city).seed_path("google_unresolved.csv")


def run_others(conn, client, todo, stats, city=CITY, unresolved=None):
    """todo는 order_others 순서. 못 찾은 행은 unresolved CSV에 적어 다음 실행에서 건너뛴다(D-086)."""
    bbox = get_city(city).bbox
    unresolved = unresolved or unresolved_path(city)
    held = []  # 연속 행 오류: 다음 성공·끝에서 error로 적는다. 연속 MAX번째로 멈추면 적지 않아 다음 실행에서 다시

    def flush():
        for pid in held:
            record_unresolved(unresolved, pid, "error")
            stats["error"] = stats.get("error", 0) + 1
        held.clear()

    for place in todo:
        query, lang = search_query(place["name_ja"], place["name_en"])
        if not query:
            record_unresolved(unresolved, place["id"], "no_name")
            stats["no_name"] = stats.get("no_name", 0) + 1
            continue
        ours = [query, place["name_ja"], place["name_en"]]
        has_geom = place["lat"] is not None
        try:
            if has_geom:
                results = client.search(query, MASK_PRO, bias=circle(place["lat"], place["lng"], BIAS_RADIUS_M),
                                        page_size=OTHER_PAGE, language=lang)
                d = judge_geom((place["lat"], place["lng"]), ours, results)
            else:
                results = client.search(query, MASK_PRO, restriction=bbox_rect(bbox), page_size=OTHER_PAGE,
                                        language=lang)
                d = judge_other(ours, results, bbox)
        except PlacesError as e:
            if not row_error(e, len(held)):
                stop_held(held)
                raise
            print(f"[resolve] 이 행만 오류({e}) → 기록 보류(다음 성공·끝에서 error로): {place['id']} {query}")
            held.append(place["id"])
            continue
        del results  # displayName·위치는 판정에만 쓰고 버린다(D-025·D-038)
        flush()
        gid = d["google_place_id"]
        if not gid:
            print(f"[resolve] 못 찾음({d['reason']}, 다음 실행에서 건너뜀): {place['id']} {query}")
            record_unresolved(unresolved, place["id"], d["reason"], d["candidate_place_id"])
            stats[d["reason"]] = stats.get(d["reason"], 0) + 1
            continue
        with conn.transaction(), conn.cursor() as cur:
            holder = cur.execute(HOLDER_SQL, {"gid": gid, "id": ""}).fetchone()
            if holder and holder[0] != place["id"]:
                kind = handle_same_google_place(cur, place, holder[0])
            else:
                kind = "saved_id" if has_geom else "cached"
                # geom 있는 장소는 자기 좌표가 있으니 구글 위치를 캐시하지 않는다(재조회 몫도 안 씀)
                cur.execute(SET_GID_SQL, {"gid": gid, "cache": not has_geom, "id": place["id"]})
                if not has_geom:
                    cur.execute(UPSERT_CACHE_SQL, {"gid": gid, "lat": d["lat"], "lng": d["lng"]})
        if kind == "conflict":
            record_unresolved(unresolved, place["id"], "conflict", gid)
        else:
            clear_unresolved(unresolved, place["id"])
        stats[kind] = stats.get(kind, 0) + 1
    flush()


# ---------- 수동 확인 CLI ----------

def review(names, manual_path, seconds=REVIEW_SECONDS, ask=input):
    rows = load_manual(manual_path)
    start = time.monotonic()
    pending = [r for r in rows if not r["decision"]]
    for i, r in enumerate(pending):
        if time.monotonic() - start > seconds:
            print(f"[review] 1시간 상자 끝. 남은 {len(pending) - i}건:")
            for x in pending[i:]:
                print(f"  {x['name_norm']} ({x['reason']})")
            break
        our = names.get(_key(r), {})
        link = (f"https://www.google.com/maps/place/?q=place_id:{r['candidate_place_id']}"
                if r["candidate_place_id"] else "(후보 없음)")
        print(f"\n[{i + 1}/{len(pending)}] {r['name_norm']} / {our.get('name_ja')} / {our.get('name_en')}")
        print(f"  사유 {r['reason']} · 핀과 거리 {r['distance_m'] or '-'}m · 후보 {link}")
        ans = ask("  y=후보 맞음, n=버림, s=건너뜀, 또는 올바른 place_id 붙여넣기 > ").strip()
        if ans == "y" and r["candidate_place_id"]:
            r["decision"] = "accept"
        elif ans == "n":
            r["decision"] = "reject"
        elif PLACE_ID_RE.fullmatch(ans):
            r["decision"] = ans
        save_manual(manual_path, rows)
    print("[review] 결정은 다음 --phase gallery 실행 때 DB에 반영됩니다.")


# ---------- 실행 ----------

def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--phase", choices=("gallery", "others"), required=True)
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="이번 실행 SearchText 최대 호출 수(≤600, 월 가드가 더 줄일 수 있음)")
    ap.add_argument("--dry-run", action="store_true", help="구글 호출·DB 쓰기 없이 할 일·예상 호출 수")
    ap.add_argument("--offline", action="store_true", help="--dry-run에서 DB도 읽지 않음(갤러리=해당 도시 seed CSV 전체)")
    ap.add_argument("--review", action="store_true", help="갤러리 수동 확인(1시간 상자, 구글·DB 안 씀)")
    ap.add_argument("--retry-unresolved", action="store_true",
                    help="others: google_unresolved.csv에 기록된 행(못 찾음·애매·병합 보류)도 다시 검색")
    ap.add_argument("--manual-csv", type=Path, default=MANUAL_CSV, help="수동 확인 CSV(기본 전국 seed/mymaps_manual.csv)")
    ap.add_argument("--details-limit", type=int, default=DETAILS_LIMIT,
                    help=f"수동 확정 Place Details 실행당 상한(기본 {DETAILS_LIMIT})")
    ap.add_argument("--city", default=CITY, choices=sorted(CITIES) + ["all"],
                    help=f"도시 코드(기본 {CITY}), all = 전국(갤러리 단계만)")
    args = ap.parse_args(argv)
    if args.city == "all" and args.phase == "others":
        ap.error("--city all은 --phase gallery에서만 씁니다(others는 도시마다).")
    return args


def select_others(others, unresolved, retry=False):
    """기록된 못 찾음 행을 빼고(retry면 포함) 처리 순서로 정렬. 반환 (할 일, 건너뛴 수)."""
    keep = [o for o in others if retry or o["id"] not in unresolved]
    return order_others(keep), len(others) - len(keep)


def print_plan(p, phase, manual_ready=0, skipped=0):
    nogeom = sum(o["lat"] is None for o in p["others"])
    print_stats(f"resolve {phase} 계획", {"갤러리": len(p["gallery"]), "위치없음": nogeom,
                                          "위치있음": len(p["others"]) - nogeom, "다음으로_미룸": p["left"],
                                          "못찾음_기록_건너뜀": skipped})
    print(f"[resolve] 예상 호출: Text Search Pro {p['calls']['search_pro']} · Place Details Essentials(수동 확정) "
          f"{manual_ready} (SearchText 하루 {DAILY_SEARCH_QUOTA} · Pro 월 무료 {PRO_MONTHLY_FREE:,})")


def main(argv=None):
    args = parse_args(argv)
    if args.phase == "gallery" and not NAMES_CSV.exists():
        raise SystemExit(f"[resolve] {NAMES_CSV.name}이 없습니다 — 갤러리 이름표를 먼저 만드세요.")
    names = load_names(NAMES_CSV) if NAMES_CSV.exists() else {}
    if args.review:
        review(names, args.manual_csv)
        return
    if args.dry_run and args.offline:
        if args.phase == "others":
            print("[resolve] others 단계는 DB의 place 목록이 필요합니다(--offline 불가).")
            return
        gallery = [{"map_id": k[0], "layer": k[1], "name_norm": k[2]} for k in names]
        ready = sum(decision_place_id(c) not in (None, "reject") for c in load_manual(args.manual_csv))
        print(f"[resolve] --offline: 갤러리 = seed/{NAMES_CSV.name} {len(names)}곳을 모두 pending으로 가정"
              "(도시는 DB에서 정하므로 --city와 무관하게 전국)")
        print_plan(plan(gallery, [], "gallery", args.limit), "gallery", min(ready, args.details_limit))
        return

    from psycopg.rows import dict_row, tuple_row

    from app.db import connect

    with connect() as conn:
        conn.row_factory = dict_row
        with conn.cursor() as cur:
            gallery, no_name, no_unit = [], 0, 0
            if args.phase == "gallery":
                rows = cur.execute(GALLERY_SQL, {"city": args.city}).fetchall()
                gallery = [r for r in rows if _key(r) in names]
                no_name = len(rows) - len(gallery)
                no_unit = next(iter(cur.execute(NO_UNIT_SQL).fetchone().values()))
                waiting = {_key(r) for r in cur.execute(MANUAL_ROWS_SQL, {"city": args.city}).fetchall()}
            others = cur.execute(OTHERS_SQL, [args.city]).fetchall() if args.phase == "others" else []
        others, skipped = (select_others(others, load_unresolved(unresolved_path(args.city)), args.retry_unresolved)
                           if args.phase == "others" else ([], 0))
        used, used_today = pro_used_this_month(), pro_used_today()
        limit = run_limit(args.limit)
        if limit < min(args.limit, DAILY_SEARCH_QUOTA):
            print(f"[resolve] 사용량 가드: 오늘 {used_today}건(하루 {DAILY_SEARCH_QUOTA}) · 이번 달 Pro 누계 {used:,}건"
                  f"(가드 {MONTHLY_PRO_GUARD:,}, 월 무료 {PRO_MONTHLY_FREE:,}) → 이번 실행 상한 {limit}건")
        p = plan(gallery, others, args.phase, limit)
        if no_name:
            print(f"[resolve] 경고: 이름표에 없는 pending 핀 {no_name}건은 검색하지 않음({NAMES_CSV.name}에 더한 뒤 다시).")
        if no_unit:
            print(f"[resolve] 경고: 주 권역 없는 대기·수동 핀(전국 기준 — 도시를 모름) {no_unit}건은 검색·반영하지 않음"
                  "(import_mymaps_kml 단위 배정·load_regions 적재 확인).")
        ready = min(args.details_limit, sum(_key(c) in waiting and decision_place_id(c) not in (None, "reject")
                                            for c in load_manual(args.manual_csv))) if args.phase == "gallery" else 0
        print_plan(p, args.phase, ready, skipped)
        conn.commit()
        if args.dry_run:
            return
        if limit == 0:
            print("[resolve] 오늘 쿼터 또는 이번 달 Pro 가드에 도달해 구글을 부르지 않고 멈춥니다"
                  "(하루: 한국 17시 이후, 월: 다음 달 태평양 시간 1일에 이어서).")
            return
        # autocommit: 읽기가 암묵 트랜잭션을 열지 않아, 행마다의 conn.transaction()이 바로 커밋된다(중간에 멈춰도 진행분 저장)
        conn.autocommit = True
        conn.row_factory = tuple_row  # 아래 쓰기 단계는 튜플로 읽는다
        # 호출마다 사용량 CSV에 바로 더한다(강제 종료로 finally가 못 돌아도 기록이 남게)
        client = PlacesClient(env_value("GOOGLE_MAPS_SERVER_KEY"),
                              on_call=lambda sku: sku == "search_pro" and record_pro_usage(args.city, 1))
        stats = {}
        try:
            if args.phase == "gallery":
                print_stats("resolve 수동 반영", apply_manual(conn, client, names, args.manual_csv,
                                                         args.details_limit, args.city))
                run_gallery(conn, client, names, p["gallery"], args.manual_csv, stats)
            else:
                run_others(conn, client, p["others"], stats, args.city)
        except PlacesError as e:
            hint = {429: "쿼터 소진 — 한국 17시 이후 같은 명령으로 이어서",
                    400: "키나 요청 형식(필드 마스크 등) 확인",
                    404: "검색 주소(SEARCH_URL) 확인"}.get(e.code, "키·API 설정·네트워크 확인")
            print(f"[resolve] 중단: {e} — 끝난 행은 저장됨. {hint}.")
            raise SystemExit(1)
        finally:
            print_stats(f"resolve {args.phase} 처리", stats)
            print_stats("resolve 실제 호출", client.calls)
            print(f"[resolve] 이번 실행 Text Search Pro {client.calls.get('search_pro', 0)}건"
                  f"(월 무료 {PRO_MONTHLY_FREE:,}건, 이번 달 기록 누계 {pro_used_this_month():,}건 — 콘솔 값과 대조)")
        if p["left"]:
            print(f"[resolve] 남은 {p['left']}곳은 다음 실행(쿼터 초기화 뒤)에서 이어집니다.")


if __name__ == "__main__":
    main()
