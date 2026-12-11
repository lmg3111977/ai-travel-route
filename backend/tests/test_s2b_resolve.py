"""S2b resolve_google_ids·name_match 시험: 구글은 가짜 HTTP(transport 주입), DB 없음.

좌표는 모두 지어낸 값이다(갤러리 핀 아님).
"""
import csv
import re
import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "scripts"))

import name_match as nm  # noqa: E402
import resolve_google_ids as rg  # noqa: E402

SEED = BACKEND / "seed" / "mymaps_names.csv"


class FakeTransport:
    """(method, url, headers, body) → 미리 넣은 응답. 받은 요청을 기록한다."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, method, url, headers, body):
        self.requests.append({"method": method, "url": url, "headers": headers,
                              "body": json.loads(body) if body else None})
        resp = self.responses.pop(0)
        if isinstance(resp, Exception):
            raise resp
        return resp


def gplace(pid, lat, lng, name=None):
    p = {"id": pid, "location": {"latitude": lat, "longitude": lng}}
    if name:
        p["displayName"] = {"text": name, "languageCode": "ja"}
    return p


# ---------- 이름 비교 ----------

def test_name_score_same_japanese_name_is_100():
    assert nm.name_score(["通天閣"], ["通天閣"]) == 100


def test_name_score_romaji_matches_english():
    # 일본어 이름을 cutlet으로 로마자화해 영어 이름과 비교(장음 ou·uu는 접는다)
    assert nm.name_score(["通天閣"], ["Tsutenkaku"]) >= 90


def test_name_score_unrelated_is_low():
    assert nm.name_score(["Osaka Castle"], ["Kuromon Market"]) < 50


def test_name_score_subset_is_not_perfect():
    # "Osaka"가 "Osaka Castle"의 일부라고 100점이 되면 안 된다(token_set 계열 금지)
    assert nm.name_score(["Osaka"], ["Osaka Castle"]) < 85


def test_name_score_ignores_empty():
    assert nm.name_score([None, ""], ["通天閣"]) == 0


# ---------- 이름 CSV ----------

def test_seed_names_cover_all_pins():
    """D-087 핀 전량 적재: 전국 KML 핀 1,907개(오사카 48 + 새 1,859) 모두 이름 행, 좌표 열 없음."""
    with SEED.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1907
    assert set(rows[0]) == {"map_id", "layer", "name_norm", "name_ja", "name_en", "confidence"}
    assert {r["confidence"] for r in rows} <= {"high", "medium", "low"}
    assert len({(r["map_id"], r["layer"], r["name_norm"]) for r in rows}) == 1907
    ja = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
    for r in rows:   # name_ja는 일본어 글자를 담는다(정식 이름이 로마자인 곳만 예외 — 그때는 영어 이름과 대소문자만 다름)
        assert not r["name_ja"] or ja.search(r["name_ja"]) or r["name_ja"].casefold() == r["name_en"].casefold(), r
        assert r["name_ja"] or not r["name_en"], r
    names = rg.load_names(SEED)
    assert names[(rows[0]["map_id"], rows[0]["layer"], rows[0]["name_norm"])]["name_ja"]


# ---------- 요청 필드 마스크(SKU) ----------

def test_gallery_search_uses_pro_mask_and_pin_bias():
    t = FakeTransport([{"places": []}])
    client = rg.PlacesClient("KEY", transport=t)
    client.search("通天閣", rg.MASK_PRO, bias=rg.circle(34.65, 135.50, rg.BIAS_RADIUS_M))
    req = t.requests[0]
    assert req["method"] == "POST" and req["url"] == rg.SEARCH_URL
    assert req["headers"]["X-Goog-FieldMask"] == "places.id,places.displayName,places.location"
    assert req["headers"]["X-Goog-Api-Key"] == "KEY"
    assert req["body"]["textQuery"] == "通天閣"
    assert req["body"]["locationBias"]["circle"]["center"] == {"latitude": 34.65, "longitude": 135.50}
    assert "KEY" not in req["url"]  # 키는 주소에 넣지 않는다(로그·오류에 남지 않게)
    assert client.calls == {"search_pro": 1}


def test_get_location_uses_details_essentials_mask():
    t = FakeTransport([{"id": "G1", "location": {"latitude": 34.1, "longitude": 135.1}}])
    client = rg.PlacesClient("KEY", transport=t)
    assert client.get_location("G1") == (34.1, 135.1)
    assert t.requests[0]["method"] == "GET"
    assert t.requests[0]["url"].endswith("/places/G1")
    assert t.requests[0]["headers"]["X-Goog-FieldMask"] == "id,location"
    assert client.calls == {"details_essentials": 1}


def test_search_without_results_returns_empty_list():
    client = rg.PlacesClient("KEY", transport=FakeTransport([{}]))
    assert client.search("없는 곳", rg.MASK_PRO) == []


def test_api_error_message_has_no_key():
    err = rg.PlacesError(403, "PERMISSION_DENIED")
    client = rg.PlacesClient("SECRETKEY", transport=FakeTransport([err]))
    with pytest.raises(rg.PlacesError) as e:
        client.search("x", rg.MASK_PRO)
    assert "SECRETKEY" not in str(e.value)


def test_api_key_never_in_repr():
    assert "SECRETKEY" not in repr(rg.PlacesClient("SECRETKEY", transport=FakeTransport([])))


# ---------- 갤러리 판정(100m·애매) ----------

PIN = (34.6525, 135.5063)
NAMES = ["通天閣", "Tsutenkaku Tower", "츠텐카쿠"]


def test_judge_matched_within_100m_and_name_ok():
    res = [gplace("G1", 34.6528, 135.5063, "通天閣")]  # 약 33m
    d = rg.judge_gallery(PIN, NAMES, res)
    assert d["status"] == "matched" and d["google_place_id"] == "G1"
    assert (d["lat"], d["lng"]) == (34.6528, 135.5063)
    assert d["distance_m"] < 100


def test_judge_manual_when_over_100m():
    res = [gplace("G1", 34.6540, 135.5063, "通天閣")]  # 약 167m
    d = rg.judge_gallery(PIN, NAMES, res)
    assert d["status"] == "manual" and d["reason"] == "far"
    assert d["google_place_id"] == "G1"  # 후보로 남긴다


def test_judge_manual_when_no_result():
    d = rg.judge_gallery(PIN, NAMES, [])
    assert d["status"] == "manual" and d["reason"] == "no_result" and d["google_place_id"] is None


def test_judge_manual_when_name_mismatch():
    res = [gplace("G1", 34.6526, 135.5063, "新世界市場")]
    d = rg.judge_gallery(PIN, NAMES, res)
    assert d["status"] == "manual" and d["reason"] == "name"


def test_judge_manual_when_ambiguous_second_result():
    # 100m 안에 이름이 같은(더 잘 맞는) 다른 장소가 또 있으면 애매
    res = [gplace("G1", 34.6526, 135.5063, "通天閣 展望台"), gplace("G2", 34.6527, 135.5064, "通天閣")]
    d = rg.judge_gallery(PIN, NAMES, res)
    assert d["status"] == "manual" and d["reason"] == "ambiguous"


def test_judge_result_never_contains_display_name():
    res = [gplace("G1", 34.6528, 135.5063, "通天閣")]
    d = rg.judge_gallery(PIN, NAMES, res)
    assert "通天閣" not in json.dumps(d, ensure_ascii=False)


# ---------- DB에 쓸 값 ----------

ROW = {"map_id": "M", "layer": "간사이", "name_norm": "츠텐카쿠", "name": "츠텐카쿠",
       "lat": PIN[0], "lng": PIN[1]}
OUR = {"name_ja": "通天閣", "name_en": "Tsutenkaku Tower", "confidence": "high"}


def test_gallery_place_row_is_google_cache_without_geom():
    d = {"status": "matched", "google_place_id": "G1", "lat": 34.6528, "lng": 135.5063, "distance_m": 33}
    p = rg.gallery_place_row(OUR, d)
    assert p["origin"] == "mymaps" and p["is_community_pick"] is True
    assert p["coord_source"] == "google_cache" and p["google_place_id"] == "G1"
    assert "lat" not in p and "lng" not in p and "geom" not in p  # 위치는 캐시에만
    assert p["name_ja"] == "通天閣" and p["lesser_known"] is False
    assert p["id"] == rg.gallery_place_row(OUR, d)["id"]  # 같은 구글 ID → 같은 장소 ID


def test_gallery_writes_null_pin_for_matched_and_manual():
    matched = {"status": "matched", "google_place_id": "G1", "lat": 1, "lng": 2, "distance_m": 3}
    manual = {"status": "manual", "reason": "far", "google_place_id": "G1", "lat": 1, "lng": 2,
              "distance_m": 300}
    for d in (matched, manual):
        params = rg.mymaps_update(ROW, d, place_id="pl_x" if d["status"] == "matched" else None)
        assert params["lat"] is None and params["lng"] is None
    assert "lat = NULL" in rg.UPDATE_MYMAPS_SQL and "lng = NULL" in rg.UPDATE_MYMAPS_SQL


def test_manual_candidate_row_keeps_no_coordinates():
    d = {"status": "manual", "reason": "far", "google_place_id": "G1", "lat": 34.6540,
         "lng": 135.5063, "distance_m": 167.2}
    c = rg.manual_candidate(ROW, d)
    assert c == {"map_id": "M", "layer": "간사이", "name_norm": "츠텐카쿠", "candidate_place_id": "G1",
                 "reason": "far", "distance_m": "167", "decision": ""}


def test_manual_csv_roundtrip(tmp_path):
    f = tmp_path / "manual.csv"
    c = rg.manual_candidate(ROW, {"status": "manual", "reason": "no_result", "google_place_id": None,
                                  "lat": None, "lng": None, "distance_m": None})
    rg.save_manual(f, [c])
    assert rg.load_manual(f) == [c]
    assert rg.load_manual(tmp_path / "없음.csv") == []


def test_manual_decision_parsing():
    assert rg.decision_place_id({"decision": "accept", "candidate_place_id": "G1"}) == "G1"
    assert rg.decision_place_id({"decision": "ChIJabc", "candidate_place_id": "G1"}) == "ChIJabc"
    assert rg.decision_place_id({"decision": "reject", "candidate_place_id": "G1"}) == "reject"
    assert rg.decision_place_id({"decision": "", "candidate_place_id": "G1"}) is None
    assert rg.decision_place_id({"decision": "accept", "candidate_place_id": ""}) is None


# ---------- 그 밖의 장소 ----------

def test_other_without_geom_needs_name_and_bbox():
    our = ["Kuromon Market", "黒門市場"]
    ok = [gplace("G1", 34.6650, 135.5060, "黒門市場")]
    assert rg.judge_other(our, ok)["google_place_id"] == "G1"
    out_of_box = [gplace("G1", 35.0, 135.76, "黒門市場")]  # 교토
    assert rg.judge_other(our, out_of_box)["google_place_id"] is None
    wrong = [gplace("G1", 34.6650, 135.5060, "大阪城")]
    assert rg.judge_other(our, wrong)["google_place_id"] is None


def test_other_without_geom_rejects_same_name_chain_branches():
    our = ["スターバックス コーヒー", None]
    two = [gplace("G1", 34.6650, 135.5060, "スターバックス コーヒー"),
           gplace("G2", 34.7000, 135.4950, "スターバックス コーヒー")]
    d = rg.judge_other(our, two)
    assert d["google_place_id"] is None and d["reason"] == "ambiguous"
    # 이름이 뚜렷이 덜 맞는 두 번째(점수 차 > AMBIGUOUS_GAP)는 애매로 보지 않는다
    castle = [gplace("G1", 34.6873, 135.5262, "大阪城"), gplace("G2", 34.6860, 135.5300, "大阪城公園")]
    assert rg.judge_other(["大阪城", "Osaka Castle"], castle)["google_place_id"] == "G1"


# ---------- 위치 있는 장소(D-086: Pro로 이름·거리 확인) ----------

GEOM = (34.6650, 135.5010)


def test_geom_place_rejects_other_name_shop_within_150m():
    res = [gplace("G1", 34.6655, 135.5012, "肉の匠 なにわ")]  # 약 58m, 다른 가게
    d = rg.judge_geom(GEOM, ["喫茶ドレミ", "Kissa Doremi"], res)
    assert d["google_place_id"] is None and d["reason"] == "name"
    assert d["candidate_place_id"] == "G1"


def test_geom_place_accepts_matching_name_within_distance():
    res = [gplace("G9", 34.6656, 135.5012, "肉の匠 なにわ"), gplace("G2", 34.6660, 135.5015, "喫茶ドレミ")]
    d = rg.judge_geom(GEOM, ["喫茶ドレミ", "Kissa Doremi"], res)  # 1등이 아니어도 이름·거리 맞는 후보
    assert d["google_place_id"] == "G2" and d["reason"] == "ok"
    assert "喫茶ドレミ" not in json.dumps(d, ensure_ascii=False)  # displayName 안 담음


def test_geom_place_rejects_matching_name_too_far():
    res = [gplace("G2", 34.6700, 135.5010, "喫茶ドレミ")]  # 약 556m
    d = rg.judge_geom(GEOM, ["喫茶ドレミ"], res)
    assert d["google_place_id"] is None and d["reason"] == "far"


def test_geom_place_rejects_two_same_name_branches_nearby():
    res = [gplace("G1", 34.6652, 135.5010, "喫茶ドレミ"), gplace("G2", 34.6648, 135.5011, "喫茶ドレミ")]
    d = rg.judge_geom(GEOM, ["喫茶ドレミ"], res)
    assert d["google_place_id"] is None and d["reason"] == "ambiguous"


# ---------- 검색어 ----------

def test_search_query_strips_romaji_tail():
    assert rg.search_query("松本城 Matsumoto-jō", None) == ("松本城", "ja")
    assert rg.search_query("富山城, Toyama-jō", "Toyama Castle") == ("富山城", "ja")
    assert rg.search_query("珈琲館 KOBE", None) == ("珈琲館 KOBE", "ja")  # 이름 일부인 영문은 둔다
    assert rg.search_query("黒門市場", "Kuromon Market") == ("黒門市場", "ja")


def test_search_query_english_name_uses_english_language():
    assert rg.search_query(None, "Kuromon Market") == ("Kuromon Market", "en")
    assert rg.search_query("", "黒門市場") == ("黒門市場", "ja")
    assert rg.search_query(None, None) == (None, None)


# ---------- 처리 순서 ----------

def test_order_others_wikivoyage_sights_first_nogeom_first():
    def pl(i, origin, theme, lat):
        return {"id": i, "origin": origin, "theme": theme, "lat": lat, "lng": lat}
    places = [pl("pl_ov_a", "overture", "food", None), pl("pl_wv_f", "wikivoyage", "food", 34.6),
              pl("pl_wv_s2", "wikivoyage", "sight", 34.6), pl("pl_wv_c", "wikivoyage", "cafe", None),
              pl("pl_wv_s1", "wikivoyage", "sight", None), pl("pl_ov_b", "overture", "cafe", 34.6)]
    assert [p["id"] for p in rg.order_others(places)] == [
        "pl_wv_s1", "pl_wv_s2", "pl_wv_c", "pl_wv_f", "pl_ov_a", "pl_ov_b"]


# ---------- 쿼터 나눔 ----------

def test_plan_respects_limit_and_counts_pro_calls():
    gallery = [{"k": i} for i in range(48)]
    others = [{"k": i, "lat": None if i < 21 else 34.6} for i in range(101)]
    p = rg.plan(gallery, others, phase="gallery", limit=140)
    assert len(p["gallery"]) == 48 and p["others"] == []
    assert p["calls"] == {"search_pro": 48}
    p = rg.plan([], others, phase="others", limit=60)
    assert p["others"] == others[:60] and p["calls"] == {"search_pro": 60} and p["left"] == 41


def test_plan_limit_cannot_exceed_daily_quota():
    assert len(rg.plan([], [{"k": i} for i in range(700)], phase="others", limit=600)["others"]) == 600
    with pytest.raises(ValueError):
        rg.plan([], [], phase="others", limit=601)


def test_default_limit_is_within_daily_quota():
    assert rg.DAILY_SEARCH_QUOTA == 600 and 0 < rg.DEFAULT_LIMIT <= rg.DAILY_SEARCH_QUOTA
    assert rg.parse_args(["--phase", "others"]).limit == rg.DEFAULT_LIMIT


# ---------- Pro 월 사용 가드 ----------

from datetime import date  # noqa: E402


def _usage(tmp_path, rows):
    path = tmp_path / "usage.csv"
    path.write_text("date,city,pro_calls\n" + "".join(f"{d},{c},{n}\n" for d, c, n in rows), encoding="utf-8")
    return path


def test_seed_usage_has_december_seed_row_187(tmp_path, monkeypatch):
    # git의 실제 기록 파일은 운영 실행마다 줄이 늘어난다 → 사본에 다른 줄을 더해도 "seed" 줄만 본다
    copy = tmp_path / "usage.csv"
    copy.write_text(rg.USAGE_CSV.read_text(encoding="utf-8") + "2026-12-11,kyoto,590\n", encoding="utf-8")
    monkeypatch.setattr(rg, "USAGE_CSV", copy)
    seed = [r for r in rg._load_usage() if r["city"] == "seed"]
    assert [(r["date"], r["pro_calls"]) for r in seed] == [("2026-12-10", "187")]
    assert rg.pro_used_this_month(today=date(2026, 12, 11)) >= 187 + 590  # 기본 경로도 바꿔 끼운 파일을 읽는다


def test_run_limit_shrinks_near_guard_and_stops_at_it(tmp_path):
    today = date(2026, 12, 11)
    path = _usage(tmp_path, [("2026-12-09", "seed", 187), ("2026-12-10", "osaka", 4000)])
    assert rg.run_limit(590, path, today) == 590  # 월 남은 613 ≥ 590
    path = _usage(tmp_path, [("2026-12-10", "seed", 4500)])
    assert rg.run_limit(590, path, today) == 300
    path = _usage(tmp_path, [("2026-12-10", "seed", rg.MONTHLY_PRO_GUARD), ("2026-12-11", "x", 50)])
    assert rg.run_limit(590, path, today) == 0
    with pytest.raises(ValueError):
        rg.run_limit(rg.DAILY_SEARCH_QUOTA + 1, path, today)


def test_run_limit_subtracts_today_calls_of_all_cities(tmp_path):
    today = date(2026, 12, 11)
    path = _usage(tmp_path, [("2026-12-10", "osaka", 590), ("2026-12-11", "osaka", 400), ("2026-12-11", "tokyo", 50)])
    assert rg.pro_used_today(path, today) == 450
    assert rg.run_limit(590, path, today) == 150  # 하루 600 − 오늘 450
    path = _usage(tmp_path, [("2026-12-11", "osaka", rg.DAILY_SEARCH_QUOTA)])
    assert rg.run_limit(590, path, today) == 0


def test_run_limit_ignores_other_months_and_missing_file(tmp_path):
    path = _usage(tmp_path, [("2026-11-30", "osaka", 4700), ("2027-01-02", "osaka", 10)])
    assert rg.run_limit(590, path, date(2026, 12, 11)) == 590
    assert rg.run_limit(590, tmp_path / "none.csv", date(2026, 12, 11)) == 590


def test_record_pro_usage_appends_only_date_city_count(tmp_path):
    path = tmp_path / "usage.csv"
    rg.record_pro_usage("osaka", 0, path, date(2026, 12, 11))  # 0건은 기록하지 않음
    assert not path.exists()
    rg.record_pro_usage("osaka", 120, path, date(2026, 12, 11))
    rg.record_pro_usage("tokyo", 30, path, date(2026, 12, 12))
    rg.record_pro_usage("osaka", 1, path, date(2026, 12, 11))  # 같은 날짜·도시는 한 줄에 더한다
    assert path.read_text(encoding="utf-8").split() == [
        "date,city,pro_calls", "2026-12-11,osaka,121", "2026-12-12,tokyo,30"]
    assert rg.pro_used_this_month(path, date(2026, 12, 20)) == 151
    assert not path.with_suffix(".tmp").exists()
    assert set(rg.USAGE_FIELDS) == {"date", "city", "pro_calls"}  # 구글 데이터 열 없음


def test_network_error_becomes_places_error(monkeypatch):
    import urllib.error

    def boom(*a, **k):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(rg.urllib.request, "urlopen", boom)
    with pytest.raises(rg.PlacesError) as e:
        rg.urllib_transport("GET", "https://example.invalid", {}, None)
    assert e.value.code == 0


def test_review_accepts_only_id_like_input(tmp_path):
    f = tmp_path / "m.csv"
    rows = [rg.manual_candidate({**ROW, "name_norm": n}, {"status": "manual", "reason": "far",
            "google_place_id": "G1", "distance_m": 150}) for n in ("a", "b")]
    rg.save_manual(f, rows)
    answers = iter(["skip this one please", "ChIJ_abc-DEF123"])
    rg.review({}, f, ask=lambda _: next(answers))
    assert [r["decision"] for r in rg.load_manual(f)] == ["", "ChIJ_abc-DEF123"]


# ---------- DB 경로(가짜 연결) ----------

class FakeConn:
    """execute를 기록하고, HOLDER_SQL에는 holders[gid]를 돌려준다."""

    def __init__(self, holders=None):
        self.sql, self.holders, self.commits = [], holders or {}, 0

    def transaction(self):
        conn = self

        class Tx:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                conn.commits += exc[0] is None

        return Tx()

    def cursor(self):
        conn = self

        class Cur:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                pass

            def execute(self, sql, params=None):
                conn.sql.append((sql, params))
                self._last = (sql, params)
                return self

            def fetchone(self):
                sql, params = self._last
                if sql == rg.HOLDER_SQL:
                    h = conn.holders.get(params["gid"])
                    return (h,) if h else None
                return None

        return Cur()


def test_run_gallery_writes_place_cache_and_nulls_pins(tmp_path):
    rows = [dict(ROW), {**ROW, "name_norm": "먼곳", "name": "먼곳"}]
    names = {rg._key(ROW): OUR}
    t = FakeTransport([{"places": [gplace("G1", 34.6528, 135.5063, "通天閣")]},
                       {"places": [gplace("G9", 34.70, 135.50, "どこか")]}])
    conn, stats, manual = FakeConn(), {}, tmp_path / "m.csv"
    rg.run_gallery(conn, rg.PlacesClient("K", transport=t), names, rows, manual, stats)
    assert stats == {"matched": 1, "manual": 1} and conn.commits == 2
    sqls = [s for s, _ in conn.sql]
    assert rg.INSERT_GALLERY_SQL in sqls and rg.UPSERT_CACHE_SQL in sqls
    ups = [p for s, p in conn.sql if s == rg.UPDATE_MYMAPS_SQL]
    assert [u["match_status"] for u in ups] == ["matched", "manual"]
    assert all(u["lat"] is None and u["lng"] is None for u in ups)
    assert all("どこか" not in json.dumps(p, ensure_ascii=False) for _, p in conn.sql)  # displayName 비저장
    assert [r["name_norm"] for r in rg.load_manual(manual)] == ["먼곳"]


def test_run_others_geom_uses_pro_with_bias_and_saves_only_id(tmp_path):
    place = {"id": "pl_ov_1", "name_ja": "喫茶ドレミ", "name_en": None, "lat": GEOM[0], "lng": GEOM[1]}
    conn, stats, unres = FakeConn(), {}, tmp_path / "u.csv"
    t = FakeTransport([{"places": [gplace("G5", 34.6652, 135.5011, "喫茶ドレミ")]}])
    client = rg.PlacesClient("K", transport=t)
    rg.run_others(conn, client, [place], stats, unresolved=unres)
    req = t.requests[0]
    assert req["headers"]["X-Goog-FieldMask"] == rg.MASK_PRO
    assert req["body"]["locationBias"] == rg.circle(GEOM[0], GEOM[1], rg.BIAS_RADIUS_M)
    assert "locationRestriction" not in req["body"] and req["body"]["languageCode"] == "ja"
    assert stats == {"saved_id": 1} and client.calls == {"search_pro": 1}
    (params,) = [p for s, p in conn.sql if s == rg.SET_GID_SQL]
    assert params == {"gid": "G5", "cache": False, "id": "pl_ov_1"}
    assert rg.UPSERT_CACHE_SQL not in [s for s, _ in conn.sql]  # 자기 좌표가 있어 구글 위치는 버림
    assert not any("34.6652" in json.dumps(p) for _, p in conn.sql if p)


def test_run_others_wrong_shop_not_saved_and_skipped_next_run(tmp_path):
    place = {"id": "pl_ov_2", "name_ja": "喫茶ドレミ", "name_en": None, "lat": GEOM[0], "lng": GEOM[1],
             "origin": "overture", "theme": "cafe"}
    conn, stats, unres = FakeConn(), {}, tmp_path / "u.csv"
    t = FakeTransport([{"places": [gplace("G1", 34.6655, 135.5012, "肉の匠 なにわ")]}])
    rg.run_others(conn, rg.PlacesClient("K", transport=t), [place], stats, unresolved=unres)
    assert stats == {"name": 1} and conn.sql == []  # DB에 아무것도 안 씀
    rec = rg.load_unresolved(unres)
    assert rec["pl_ov_2"]["reason"] == "name" and rec["pl_ov_2"]["candidate_place_id"] == "G1"
    assert "肉の匠" not in unres.read_text(encoding="utf-8")  # displayName은 파일에도 없음
    todo, skipped = rg.select_others([place], rec)
    assert todo == [] and skipped == 1                 # 다음 실행: 다시 검색 안 함
    todo, skipped = rg.select_others([place], rec, retry=True)
    assert todo == [place] and skipped == 0           # --retry-unresolved
    # 다시 시도해 찾으면 기록에서 지운다
    t2 = FakeTransport([{"places": [gplace("G2", 34.6652, 135.5011, "喫茶ドレミ")]}])
    rg.run_others(FakeConn(), rg.PlacesClient("K", transport=t2), [place], {}, unresolved=unres)
    assert rg.load_unresolved(unres) == {}


def test_run_others_conflict_is_recorded(tmp_path, monkeypatch):
    place = {"id": "pl_ov_3", "name_ja": "喫茶ドレミ", "name_en": None, "lat": GEOM[0], "lng": GEOM[1]}
    monkeypatch.setattr(rg, "handle_same_google_place", lambda cur, p, h: "conflict")
    conn, stats, unres = FakeConn(holders={"G5": "pl_wv_9"}), {}, tmp_path / "u.csv"
    t = FakeTransport([{"places": [gplace("G5", 34.6652, 135.5011, "喫茶ドレミ")]}])
    rg.run_others(conn, rg.PlacesClient("K", transport=t), [place], stats, unresolved=unres)
    assert stats == {"conflict": 1}
    assert rg.load_unresolved(unres)["pl_ov_3"]["reason"] == "conflict"
    assert rg.SET_GID_SQL not in [s for s, _ in conn.sql]


# ---------- 다도시(--city) ----------

TOKYO = {"min_lat": 35.53, "max_lat": 35.82, "min_lng": 139.56, "max_lng": 139.92}


def test_seed_paths_are_per_city():
    assert rg.NAMES_CSV == SEED and rg.MANUAL_CSV == BACKEND / "seed" / "mymaps_manual.csv"
    a = rg.parse_args(["--phase", "gallery"])
    assert a.city == "osaka" and a.manual_csv == rg.MANUAL_CSV
    t = rg.parse_args(["--phase", "gallery", "--city", "tokyo"])
    assert t.manual_csv == BACKEND / "seed" / "tokyo_mymaps_manual.csv"
    with pytest.raises(SystemExit):
        rg.parse_args(["--phase", "gallery", "--city", "seoul"])


def test_gallery_sql_takes_city_bbox():
    sql = " ".join(rg.GALLERY_SQL.split())
    assert "lat BETWEEN %(min_lat)s AND %(max_lat)s AND lng BETWEEN %(min_lng)s AND %(max_lng)s" in sql
    import re
    assert set(re.findall(r"%\((\w+)\)s", rg.GALLERY_SQL)) == set(rg.get_city("tokyo").bbox)  # execute(SQL, bbox)
    assert rg.get_city("tokyo").bbox == TOKYO


def test_tokyo_offline_gallery_needs_its_own_names_csv(capsys):
    if (BACKEND / "seed" / "tokyo_mymaps_names.csv").exists():
        pytest.skip("도쿄 이름표가 이미 있음")
    with pytest.raises(SystemExit, match="tokyo_mymaps_names.csv"):
        rg.main(["--city", "tokyo", "--phase", "gallery", "--dry-run", "--offline"])
    rg.main(["--phase", "gallery", "--dry-run", "--offline"])  # 오사카는 그대로
    assert "mymaps_names.csv 1907곳" in capsys.readouterr().out


def test_judge_other_uses_city_bbox():
    our = ["浅草寺", None]
    sensoji = [gplace("G1", 35.7148, 139.7967, "浅草寺")]
    assert rg.judge_other(our, sensoji)["google_place_id"] is None          # 기본 오사카 bbox 밖
    assert rg.judge_other(our, sensoji, TOKYO)["google_place_id"] == "G1"


def test_run_others_tokyo_restricts_search_to_tokyo_bbox(tmp_path):
    place = {"id": "pl_wv_1", "name_ja": "浅草寺", "name_en": None, "lat": None, "lng": None}
    conn, stats = FakeConn(), {}
    t = FakeTransport([{"places": [gplace("G1", 35.7148, 139.7967, "浅草寺")]}])
    rg.run_others(conn, rg.PlacesClient("K", transport=t), [place], stats, "tokyo", tmp_path / "u.csv")
    assert stats == {"cached": 1}
    assert t.requests[0]["body"]["locationRestriction"] == rg.bbox_rect(TOKYO)
    (params,) = [p for s, p in conn.sql if s == rg.SET_GID_SQL]
    assert params["cache"] is True and rg.UPSERT_CACHE_SQL in [s for s, _ in conn.sql]
    assert rg.unresolved_path("tokyo") == BACKEND / "seed" / "tokyo_google_unresolved.csv"


def test_run_gallery_tokyo_without_pin_biases_to_tokyo_and_sets_city(tmp_path):
    row = {"map_id": "M", "layer": "간토", "name_norm": "센소지", "name": "센소지", "lat": None, "lng": None}
    t = FakeTransport([{"places": [gplace("G1", 35.7148, 139.7967, "浅草寺")]}])
    conn = FakeConn()
    rg.run_gallery(conn, rg.PlacesClient("K", transport=t), {}, [row], tmp_path / "m.csv", {}, "tokyo")
    assert t.requests[0]["body"]["locationBias"] == rg.bbox_rect(TOKYO)
    assert rg.gallery_place_row({}, {"google_place_id": "G1"}, "tokyo")["city"] == "tokyo"
    assert rg.gallery_place_row({}, {"google_place_id": "G1"})["city"] == "osaka"


class ManualConn(FakeConn):
    """MANUAL_ROWS_SQL에 두 도시의 manual 행을 돌려준다."""

    def __init__(self, rows):
        super().__init__()
        self.rows = rows

    def cursor(self):
        cur, rows = super().cursor(), self.rows
        cur.fetchall = lambda: rows
        return cur


def test_apply_manual_only_touches_this_citys_names(tmp_path, capsys):
    osaka_key, tokyo_key = ("M1", "간사이", "오사카성"), ("M2", "간토", "센소지")
    conn = ManualConn([(*osaka_key, "오사카성"), (*tokyo_key, "센소지")])
    manual = tmp_path / "tokyo_manual.csv"
    rg.save_manual(manual, [
        dict(zip(("map_id", "layer", "name_norm"), k), candidate_place_id="", reason="far", distance_m="",
             decision="reject")
        for k in (tokyo_key, osaka_key)  # osaka_key: 잘못 섞여 들어온 오사카 행
    ])
    names = {tokyo_key: {"name_ja": "浅草寺"}}  # 도쿄 이름표
    stats = rg.apply_manual(conn, rg.PlacesClient("K", transport=FakeTransport([])), names, manual, "tokyo")
    assert stats == {"accepted": 0, "rejected": 1, "undecided": 0}
    ups = [p for s, p in conn.sql if s == rg.UPDATE_MYMAPS_SQL]
    assert [u["name_norm"] for u in ups] == ["센소지"]  # 오사카 manual 행은 건드리지 않음
    assert "DB의 manual" not in capsys.readouterr().out  # 오사카 행을 '도쿄 CSV에서 빠졌다'고 세지 않음


def test_gallery_rows_are_this_citys_names_only():
    pin = {"map_id": "M", "layer": "L", "name_norm": "a", "name": "a", "lat": 35.7, "lng": 139.8}
    expired = dict(pin, name_norm="b", lat=None, lng=None)   # 30일 만료·manual을 되돌린 행
    not_listed = dict(pin, name_norm="c")                    # bbox 안이지만 names CSV에 없음
    unknown = dict(pin, name_norm="d", lat=None, lng=None)   # 좌표 없고 names에도 없음(다른 도시일 수 있음)
    names = {rg._key(pin): {}, rg._key(expired): {}}
    assert rg.city_gallery_rows([pin, expired, not_listed, unknown], names) == ([pin, expired], 1, 1)
    assert "(lat IS NULL AND lng IS NULL)" in rg.GALLERY_SQL


def test_main_gallery_dry_run_plans_only_this_citys_names(monkeypatch, tmp_path, capsys):
    import app.db

    names_csv = tmp_path / "names.csv"
    with names_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["map_id", "layer", "name_norm", "name_ja", "name_en", "confidence"])
        w.writerow(["M", "L", "listed", "", "", "high"])
        w.writerow(["M", "L", "expired", "", "", "high"])
    pending = [{"map_id": "M", "layer": "L", "name_norm": n, "name": n, "lat": lat, "lng": lng}
               for n, lat, lng in [("listed", 35.7, 139.8), ("expired", None, None),
                                   ("not_listed", 35.7, 139.8), ("unknown", None, None)]]
    seen = {}

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def execute(self, sql, params=None):
            seen.setdefault(sql, params)
            self.rows = pending if sql == rg.GALLERY_SQL else []
            return self

        def fetchall(self):
            return self.rows

        def __iter__(self):
            return iter(self.rows)

    class Conn:
        row_factory = None

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def cursor(self):
            return Cur()

        def commit(self):
            pass

    monkeypatch.setattr(app.db, "connect", lambda: Conn())
    monkeypatch.setattr(type(rg.get_city("tokyo")), "seed_path", lambda self, name: names_csv
                        if name == "mymaps_names.csv" else tmp_path / name)
    rg.main(["--city", "tokyo", "--phase", "gallery", "--dry-run"])
    out = capsys.readouterr().out
    assert seen[rg.GALLERY_SQL] == rg.get_city("tokyo").bbox
    assert "갤러리=2" in out  # listed + expired
    assert "pending 핀 1건은 검색하지 않음" in out and "pending 핀 1건 건너뜀" in out


def test_main_others_dry_run_shows_pro_calls_and_skips_recorded(monkeypatch, tmp_path, capsys):
    import app.db

    others = [{"id": f"pl_ov_{i}", "name_ja": "喫茶", "name_en": None, "origin": "overture", "theme": "cafe",
               "lat": None if i < 2 else 34.6, "lng": None if i < 2 else 135.5} for i in range(5)]
    rg.record_unresolved(tmp_path / "google_unresolved.csv", "pl_ov_4", "no_result")

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def execute(self, sql, params=None):
            self.rows = others if sql == rg.OTHERS_SQL else []
            return self

        def fetchall(self):
            return self.rows

        def __iter__(self):
            return iter(self.rows)

    class Conn:
        row_factory = None

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def cursor(self):
            return Cur()

        def commit(self):
            pass

    monkeypatch.setattr(app.db, "connect", lambda: Conn())
    monkeypatch.setattr(type(rg.get_city("osaka")), "seed_path", lambda self, name: tmp_path / name)
    monkeypatch.setattr(rg, "USAGE_CSV", tmp_path / "usage.csv")  # git의 실제 기록 파일을 읽지 않는다
    monkeypatch.setattr(rg, "PlacesClient", lambda *a, **k: pytest.fail("dry-run에서 구글을 부르면 안 됨"))
    rg.main(["--phase", "others", "--dry-run", "--limit", "3"])
    out = capsys.readouterr().out
    assert "예상 호출: Text Search Pro 3" in out
    assert "못찾음_기록_건너뜀=1" in out and "다음으로_미룸=1" in out


# ---------- main 실제 실행(가짜 DB·가짜 구글) ----------

class RunConn(FakeConn):
    """main의 읽기(OTHERS_SQL)와 행마다의 쓰기를 받는 가짜 연결."""

    def __init__(self, others):
        super().__init__()
        self.others, self.row_factory, self.autocommit = others, None, False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def commit(self):
        pass

    def cursor(self):
        cur, others = super().cursor(), self.others
        execute = cur.execute

        def run(sql, params=None):
            execute(sql, params)
            cur.rows = others if sql == rg.OTHERS_SQL else []
            return cur

        cur.execute, cur.fetchall, cur.__class__.__iter__ = run, lambda: cur.rows, lambda c: iter(c.rows)
        return cur


def _run_main(monkeypatch, tmp_path, others, responses, usage_rows, argv=()):
    import app.db

    usage = _usage(tmp_path, usage_rows)
    t = FakeTransport(responses)
    conn = RunConn(others)
    monkeypatch.setattr(app.db, "connect", lambda: conn)
    monkeypatch.setattr(type(rg.get_city("osaka")), "seed_path", lambda self, name: tmp_path / name)
    monkeypatch.setattr(rg, "USAGE_CSV", usage)
    monkeypatch.setattr(rg, "billing_today", lambda: date(2026, 12, 11))
    monkeypatch.setattr(rg, "env_value", lambda name: "K")
    real = rg.PlacesClient
    monkeypatch.setattr(rg, "PlacesClient", lambda key, **k: real(key, transport=t, **k))
    rg.main(["--phase", "others", *argv])
    return t, conn, usage


def _cafes(n):
    return [{"id": f"pl_ov_{i}", "name_ja": "喫茶ドレミ", "name_en": None, "origin": "overture", "theme": "cafe",
             "lat": GEOM[0], "lng": GEOM[1]} for i in range(n)]


def test_main_429_midway_records_usage_and_guard_shrinks_plan(monkeypatch, tmp_path, capsys):
    hit = {"places": [gplace("G5", 34.6652, 135.5011, "喫茶ドレミ")]}
    # 월 누계 4,797 → 가드가 이번 실행을 3건으로 줄인다. 2번째 호출에서 429.
    with pytest.raises(SystemExit):
        _run_main(monkeypatch, tmp_path, _cafes(5), [hit, rg.PlacesError(429, "RESOURCE_EXHAUSTED")],
                  [("2026-12-01", "seed", rg.MONTHLY_PRO_GUARD - 3)])
    out = capsys.readouterr().out
    assert "이번 실행 상한 3건" in out and "예상 호출: Text Search Pro 3" in out
    assert "쿼터 소진" in out
    usage = tmp_path / "usage.csv"
    assert rg.pro_used_today(usage, date(2026, 12, 11)) == 2  # 성공 1 + 429 1, 호출마다 기록됨
    assert rg.run_limit(590, usage, date(2026, 12, 11)) == 1     # 다음 실행은 남은 1건만


def test_main_records_each_call_even_if_killed(monkeypatch, tmp_path):
    hit = {"places": [gplace("G5", 34.6652, 135.5011, "喫茶ドレミ")]}

    class Killed(Exception):  # PlacesError가 아니라 main이 잡지 않는다
        pass

    # 3번째 호출 중 강제 종료 흉내. 기록은 finally가 아니라 호출마다라서 종료 직전 호출까지 파일에 있다
    with pytest.raises(Killed):
        _run_main(monkeypatch, tmp_path, _cafes(5), [hit, hit, Killed()], [], ["--limit", "5"])
    assert rg.pro_used_today(tmp_path / "usage.csv", date(2026, 12, 11)) == 3


def test_main_row_error_400_records_row_and_continues(monkeypatch, tmp_path):
    hit = {"places": [gplace("G5", 34.6652, 135.5011, "喫茶ドレミ")]}
    bad = rg.PlacesError(400, "INVALID_ARGUMENT Invalid textQuery")
    _, conn, _ = _run_main(monkeypatch, tmp_path, _cafes(4), [bad, bad, hit, bad], [])
    rec = rg.load_unresolved(tmp_path / "google_unresolved.csv")
    assert {k: v["reason"] for k, v in rec.items()} == {"pl_ov_0": "error", "pl_ov_1": "error", "pl_ov_3": "error"}
    assert [p["id"] for s, p in conn.sql if s == rg.SET_GID_SQL] == ["pl_ov_2"]  # 오류 뒤 행도 처리됨
    assert rg.pro_used_today(tmp_path / "usage.csv", date(2026, 12, 11)) == 4  # 성공 뒤 연속 수는 0부터


@pytest.mark.parametrize("code", [0, 401, 403, 404, 429])
def test_main_stops_on_auth_quota_network_errors(monkeypatch, tmp_path, code):
    with pytest.raises(SystemExit):
        _run_main(monkeypatch, tmp_path, _cafes(3), [rg.PlacesError(code)], [])
    assert rg.load_unresolved(tmp_path / "google_unresolved.csv") == {}  # 그 행을 못 찾음으로 적지 않음


@pytest.mark.parametrize("status", ["INVALID_ARGUMENT API key not valid. Please pass a valid API key.",
                                    "INVALID_ARGUMENT Request rejected. API_KEY_EXPIRED"])
def test_main_stops_on_api_key_400(monkeypatch, tmp_path, status):
    # 구글은 틀린·만료 키에 400 INVALID_ARGUMENT(reason API_KEY_INVALID 등)로 답한다 → 첫 행에서 멈춤
    with pytest.raises(SystemExit):
        _run_main(monkeypatch, tmp_path, _cafes(3), [rg.PlacesError(400, status)], [])
    assert rg.load_unresolved(tmp_path / "google_unresolved.csv") == {}


def test_main_stops_on_consecutive_400_without_marking_rows(monkeypatch, tmp_path, capsys):
    # 모든 행이 400이면(필드 마스크 등 요청 전체 문제) 3번째에서 멈추고, 앞 두 행도 적지 않아 다음 실행에서 다시 찾는다
    bad = rg.PlacesError(400, "INVALID_ARGUMENT")
    with pytest.raises(SystemExit):
        _run_main(monkeypatch, tmp_path, _cafes(5), [bad] * 5, [])
    assert rg.load_unresolved(tmp_path / "google_unresolved.csv") == {}
    assert rg.pro_used_today(tmp_path / "usage.csv", date(2026, 12, 11)) == 3
    out = capsys.readouterr().out  # 같은 행들에서 매번 멈추면 손으로 고치도록 id와 원인 안내를 보여 준다
    assert "기록하지 않음(다음 실행에서 다시): pl_ov_0, pl_ov_1" in out and "요청 형식" in out


def test_transport_puts_error_reason_in_status(monkeypatch):
    import io
    import urllib.error

    body = json.dumps({"error": {"code": 400, "message": None, "status": "INVALID_ARGUMENT",
                                 "details": [{"reason": "API_KEY_INVALID"}]}}).encode()

    def fail(req, timeout):
        raise urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(body))

    monkeypatch.setattr(rg.urllib.request, "urlopen", fail)
    with pytest.raises(rg.PlacesError) as ei:
        rg.urllib_transport("POST", "https://x.invalid/", {}, "{}")
    assert ei.value.status == "INVALID_ARGUMENT  API_KEY_INVALID" and not rg.row_error(ei.value, 0)


def test_run_gallery_consecutive_400_stops_without_marking(tmp_path):
    conn, stats, manual = FakeConn(), {}, tmp_path / "m.csv"
    rows = [dict(ROW, name_norm=f"n{i}") for i in range(3)]
    t = FakeTransport([rg.PlacesError(400, "INVALID_ARGUMENT")] * 3)
    with pytest.raises(rg.PlacesError):
        rg.run_gallery(conn, rg.PlacesClient("K", transport=t), {rg._key(r): OUR for r in rows}, rows, manual, stats)
    assert stats == {} and rg.load_manual(manual) == [] and conn.sql == []  # 핀·pending 그대로


def test_run_gallery_row_error_goes_to_manual(tmp_path):
    conn, stats, manual = FakeConn(), {}, tmp_path / "m.csv"
    t = FakeTransport([rg.PlacesError(400, "INVALID_ARGUMENT")])
    rg.run_gallery(conn, rg.PlacesClient("K", transport=t), {rg._key(ROW): OUR}, [dict(ROW)], manual, stats)
    assert stats == {"manual": 1}
    assert [r["reason"] for r in rg.load_manual(manual)] == ["error"]
