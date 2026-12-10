"""같은 장소 짝짓기·병합 + lesser_known 재계산 — S2b(D-038·D-040·A-4·A-6).

  python -X utf8 scripts/match_places.py --dry-run --sample   → DB 없이 가짜 입력으로 판정·묶음 출력
  python -X utf8 scripts/match_places.py --dry-run            → DB 읽기만, 병합 계획·수동 확인 목록
  python -X utf8 scripts/match_places.py                      → 병합 + lesser_known 재계산
  python -X utf8 scripts/match_places.py --review             → 수동 확인(1시간 상자), 결정은 seed/match_decisions.csv
  python -X utf8 scripts/match_places.py --city tokyo --dry-run   → 도쿄 장소만, 결정은 seed/tokyo_match_decisions.csv

위치: geom, 없으면 place_geo_cache(구글 캐시, 갤러리 장소). PostGIS로 300m 안 쌍을 찾고(100m 먼저 판정),
이름 점수(name_match: rapidfuzz + cutlet 로마자)로 판정한다.
  100m 안: 점수 ≥85 병합, 60~85 수동 확인 / 100~300m: ≥95 병합, 75~95 수동 확인  [조정]
묶음 안에 서로 다른 외부 ID(구글 place_id·gers_id·위키보이지 키)가 둘 생기면 묶지 않고 수동 확인으로 보낸다.
병합(정본): 먼저 생긴 행이 남는다. place에 생성 시각 열이 없어 적재 순서(위키보이지 → Overture: S2a, 갤러리: S2b)로
정한다. 나머지는 merged_into + active=false, 외부 ID·is_community_pick·in_wikivoyage는 남는 행으로 옮기고 병합된 행의
외부 ID는 NULL. 남는 행이 갤러리 장소(is_community_pick)가 되면 geom NULL·coord_source=google_cache.
place는 DELETE하지 않는다.
lesser_known(A-4): 갤러리에도, 위키보이지 본 문서 See에도 없으면 true. 병합된 행까지 보고 매번 다시 계산한다.
"""
import argparse
import csv
import json
import time
from pathlib import Path

from ingest_common import BACKEND, CITY, add_city_arg, get_city, print_stats
from name_match import name_score

NEAR_M, FAR_M = 100, 300
NEAR_MERGE, NEAR_MANUAL = 85, 60   # [조정]
FAR_MERGE, FAR_MANUAL = 95, 75     # [조정]
MANUAL_MIN = NEAR_MANUAL
DUP_M = 50                         # S2b 끝 기준 "중복 의심(50m 안 + 이름 유사)"
ORIGIN_RANK = {"wikivoyage": 0, "overture": 1, "mymaps": 2}
EXTERNAL_IDS = ("google_place_id", "gers_id", "wikivoyage_key")
COALESCE_FIELDS = EXTERNAL_IDS + ("wikidata_qid", "name_ja", "name_en", "name_ko", "theme", "area")
DECISIONS_CSV = get_city(CITY).seed_path("match_decisions.csv")
SAMPLE = BACKEND / "tests" / "fixtures" / "s2b_sample.json"
REVIEW_SECONDS = 3600


# ---------- 판정 ----------

def classify(dist, score):
    if dist <= NEAR_M:
        return "merge" if score >= NEAR_MERGE else "manual" if score >= NEAR_MANUAL else "none"
    if dist <= FAR_M:
        return "merge" if score >= FAR_MERGE else "manual" if score >= FAR_MANUAL else "none"
    return "none"


def _names(p):
    return [p.get("name_ja"), p.get("name_en"), p.get("name_ko")]


def score_pairs(raw_pairs, places):
    out = []
    for a, b, dist in raw_pairs:
        score = name_score(_names(places[a]), _names(places[b]))
        out.append({"a": a, "b": b, "dist": dist, "score": score, "cls": classify(dist, score)})
    return out


def _pair_key(a, b):
    return (a, b) if a < b else (b, a)


def cluster(pairs, places, decisions=None):
    """병합 쌍을 묶는다(점수 높은 순). 반환 (묶음 목록[set], 수동 확인 쌍 목록)."""
    decisions = decisions or {}
    parent = {}

    def find(x):
        while parent.get(x, x) != x:
            x = parent[x]
        return x

    members = {}
    merge, manual = [], []
    for p in pairs:
        d = decisions.get(_pair_key(p["a"], p["b"]))
        if d == "different":
            continue
        if d == "same" or p["cls"] == "merge":
            merge.append(p)
        elif p["cls"] == "manual":
            manual.append(p)
    for p in sorted(merge, key=lambda p: (-p["score"], p["dist"])):
        ra, rb = find(p["a"]), find(p["b"])
        if ra == rb:
            continue
        ga, gb = members.get(ra, {p["a"]}), members.get(rb, {p["b"]})
        decided = decisions.get(_pair_key(p["a"], p["b"])) == "same"  # 사람이 정한 것은 충돌 검사보다 우선
        conflict = any(len({places[x][k] for x in ga | gb if places[x].get(k)}) > 1 for k in EXTERNAL_IDS)
        if conflict and not decided:
            manual.append(p)
            continue
        parent[rb] = ra
        members[ra] = ga | gb
        members.pop(rb, None)
    return [g for g in members.values()], manual


# ---------- 병합 ----------

def merge_plan(rows):
    rows = sorted(rows, key=lambda r: (ORIGIN_RANK[r["origin"]], r["id"]))
    survivor, losers = rows[0], rows[1:]
    s = {k: next((r[k] for r in rows if r.get(k)), None) for k in COALESCE_FIELDS}
    s["is_community_pick"] = any(r["is_community_pick"] for r in rows)
    s["in_wikivoyage"] = any(r["in_wikivoyage"] for r in rows)
    geom_from = None
    if s["is_community_pick"]:
        s["geom_null"], s["coord_source"] = True, "google_cache"
    else:
        s["geom_null"], s["coord_source"] = False, survivor["coord_source"]
        if not survivor["has_geom"]:
            src = next((r for r in losers if r["has_geom"]), None)
            if src:
                geom_from, s["coord_source"] = src["id"], src["coord_source"]
    return {"survivor": survivor["id"], "losers": [r["id"] for r in losers], "set": s, "geom_from": geom_from}


LOSER_SQL = """
UPDATE place SET gers_id = NULL, wikivoyage_key = NULL, google_place_id = NULL,
       merged_into = %(survivor)s, active = false, updated_at = now()
WHERE id = ANY(%(losers)s)
"""
FLATTEN_SQL = "UPDATE place SET merged_into = %(survivor)s WHERE merged_into = ANY(%(losers)s)"
SURVIVOR_SQL = """
UPDATE place SET google_place_id = %(google_place_id)s, gers_id = %(gers_id)s,
       wikivoyage_key = %(wikivoyage_key)s, wikidata_qid = %(wikidata_qid)s,
       name_ja = %(name_ja)s, name_en = %(name_en)s, name_ko = %(name_ko)s, theme = %(theme)s, area = %(area)s,
       is_community_pick = %(is_community_pick)s, in_wikivoyage = %(in_wikivoyage)s,
       overture_sources = COALESCE(overture_sources, (SELECT l.overture_sources FROM place l
                          WHERE l.id = ANY(%(losers)s) AND l.overture_sources IS NOT NULL LIMIT 1)),
       geom = CASE WHEN %(geom_null)s THEN NULL
                   WHEN %(geom_from)s::text IS NOT NULL THEN (SELECT g.geom FROM place g WHERE g.id = %(geom_from)s)
                   ELSE geom END,
       coord_source = %(coord_source)s, updated_at = now()
WHERE id = %(survivor)s
"""
MYMAPS_SQL = "UPDATE mymaps_row SET place_id = %(survivor)s WHERE place_id = ANY(%(losers)s)"
TEXT_SQL = """
UPDATE place_text t SET place_id = %(survivor)s WHERE t.place_id = ANY(%(losers)s)
  AND NOT EXISTS (SELECT 1 FROM place_text s WHERE s.place_id = %(survivor)s
                  AND s.source = t.source AND s.lang = t.lang)
"""


def apply_merge(cur, plan):
    base = {"survivor": plan["survivor"], "losers": plan["losers"]}
    cur.execute(LOSER_SQL, base)  # 외부 ID unique 제약 때문에 먼저 비운다
    cur.execute(FLATTEN_SQL, base)
    cur.execute(SURVIVOR_SQL, {**base, **plan["set"], "geom_from": plan["geom_from"]})
    cur.execute(MYMAPS_SQL, base)
    cur.execute(TEXT_SQL, base)


PLACE_COLS_SQL = """
SELECT id, origin, name_ja, name_en, name_ko, theme, area, gers_id, wikivoyage_key, google_place_id,
       wikidata_qid, is_community_pick, in_wikivoyage, coord_source, geom IS NOT NULL AS has_geom,
       active, merged_into, lesser_known
FROM place
"""


def fetch_places(cur, ids):
    from psycopg.rows import dict_row

    with cur.connection.cursor(row_factory=dict_row) as c:
        return c.execute(PLACE_COLS_SQL + " WHERE id = ANY(%s) ORDER BY id", [list(ids)]).fetchall()


def merge_ids(cur, ids):
    plan = merge_plan(fetch_places(cur, ids))
    apply_merge(cur, plan)
    return plan


# ---------- lesser_known(A-4) ----------

def lesser_known_updates(rows):
    famous = set()
    for w in rows:
        root = w["merged_into"] or w["id"]
        if w["is_community_pick"] or (w["origin"] == "wikivoyage" and w["area"] is None and w["theme"] == "sight"):
            famous.add(root)
    out = []
    for p in rows:
        if p["active"]:
            new = p["id"] not in famous
            if new != p["lesser_known"]:
                out.append((p["id"], new))
    return out


LESSER_SQL = "UPDATE place SET lesser_known = %s, updated_at = now() WHERE id = %s"


# ---------- 결정 파일 ----------

def load_decisions(path=DECISIONS_CSV):
    path = Path(path)
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {_pair_key(r["a"], r["b"]): r["decision"] for r in csv.DictReader(f)}


def save_decision(path, a, b, decision):
    d = load_decisions(path)
    d[_pair_key(a, b)] = decision
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["a", "b", "decision"])
        for (x, y), v in sorted(d.items()):
            w.writerow([x, y, v])


def _label(p):
    return f"{p['id']} [{p['origin']}] {p.get('name_ja') or ''} / {p.get('name_en') or ''}"


def review(manual, places, path=DECISIONS_CSV, seconds=REVIEW_SECONDS, ask=input, clock=time.monotonic):
    start = clock()
    for i, p in enumerate(manual):
        if clock() - start > seconds:
            print(f"[review] 1시간 상자 끝. 남은 {len(manual) - i}건은 목록만 남김:")
            for q in manual[i:]:
                print(f"  {_label(places[q['a']])}  ↔  {_label(places[q['b']])}")
            return
        print(f"\n[{i + 1}/{len(manual)}] 거리 {p['dist']:.0f}m · 이름 점수 {p['score']:.0f}")
        print(f"  {_label(places[p['a']])}\n  {_label(places[p['b']])}")
        ans = ask("  y=같은 장소, n=다른 장소, s=건너뜀 > ").strip().lower()
        if ans in ("y", "n"):
            save_decision(path, p["a"], p["b"], "same" if ans == "y" else "different")
    print("[review] 끝. 다시 match_places를 돌리면 결정이 반영됩니다.")


# ---------- 입력 ----------

PAIRS_SQL = """
WITH pts AS (
  SELECT p.id, COALESCE(p.geom, ST_SetSRID(ST_MakePoint(c.lng, c.lat), 4326)::geography) AS g
  FROM place p LEFT JOIN place_geo_cache c ON c.google_place_id = p.google_place_id
  WHERE p.active AND p.city = %(city)s
)
SELECT a.id, b.id, ST_Distance(a.g, b.g)
FROM pts a JOIN pts b ON a.id < b.id AND ST_DWithin(a.g, b.g, %(radius)s)
WHERE a.g IS NOT NULL AND b.g IS NOT NULL
ORDER BY 3
"""


def sample_input(path=SAMPLE):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    places = {}
    for p in data["places"]:
        row = {"name_ja": None, "name_en": None, "name_ko": None, "theme": None, "area": None,
               "gers_id": None, "wikivoyage_key": None, "google_place_id": None, "wikidata_qid": None,
               "is_community_pick": False, "in_wikivoyage": False, "active": True, "merged_into": None,
               "lesser_known": False, **p}
        places[row["id"]] = row
    return places, [tuple(x) for x in data["pairs"]]


NO_COORD_SQL = """
SELECT count(*) FROM place p LEFT JOIN place_geo_cache c ON c.google_place_id = p.google_place_id
WHERE p.active AND p.city = %s AND p.geom IS NULL AND c.google_place_id IS NULL
"""


def db_input(conn, city=CITY):
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as c:
        rows = c.execute(PLACE_COLS_SQL + " WHERE city = %s", [city]).fetchall()
        no_coord = c.execute(NO_COORD_SQL, [city]).fetchone()["count"]
    if no_coord:
        print(f"[match] 위치가 없어 비교하지 못한 활성 장소 {no_coord}곳(resolve --phase others 뒤 다시 실행)")
    with conn.cursor() as c:
        pairs = c.execute(PAIRS_SQL, {"city": city, "radius": FAR_M}).fetchall()
    return {r["id"]: r for r in rows}, pairs


def suspected_duplicates(scored, decisions=None):
    """S2b 끝 기준 검사: 50m 안 + 이름 유사, 수동으로 '다른 장소'라고 정한 쌍은 뺀다."""
    decisions = decisions or {}
    return [p for p in scored if p["dist"] <= DUP_M and p["score"] >= MANUAL_MIN
            and decisions.get(_pair_key(p["a"], p["b"])) != "different"]


def report(places, scored, groups, manual, decisions, label=""):
    active = {k: v for k, v in places.items() if v["active"]}
    print_stats(f"match{label}", {"장소": len(active), "300m_안_쌍": len(scored),
                                  "병합_묶음": len(groups), "병합될_행": sum(len(g) - 1 for g in groups),
                                  "수동_확인": len(manual),
                                  "중복_의심_50m": len(suspected_duplicates(scored, decisions))})
    for g in groups:
        plan = merge_plan([places[x] for x in g])
        print(f"  병합 묶음: 남김 {_label(places[plan['survivor']])} ← {', '.join(plan['losers'])}")
    for p in manual:
        print(f"  수동 확인: {_label(places[p['a']])} ↔ {_label(places[p['b']])} "
              f"({p['dist']:.0f}m, {p['score']:.0f}점)")


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="DB를 바꾸지 않고 판정·병합 계획만 출력")
    ap.add_argument("--sample", action="store_true", help="DB 대신 tests/fixtures/s2b_sample.json(가짜 입력)")
    ap.add_argument("--review", action="store_true", help="수동 확인 쌍을 하나씩 묻는다(1시간 상자)")
    add_city_arg(ap)
    ap.add_argument("--decisions", type=Path, default=None,
                    help="수동 결정 CSV(기본 seed/<도시 접두어>match_decisions.csv, 오사카는 접두어 없음)")
    args = ap.parse_args(argv)
    if args.decisions is None:
        args.decisions = get_city(args.city).seed_path("match_decisions.csv")
    return args


def main(argv=None):
    args = parse_args(argv)
    decisions = load_decisions(args.decisions)
    if args.sample:
        print("[match] [가짜 입력] tests/fixtures/s2b_sample.json")
        places, raw = sample_input()
        scored = score_pairs(raw, places)
        groups, manual = cluster(scored, places, decisions)
        report(places, scored, groups, manual, decisions)
        print_stats("match lesser_known 바뀔 행", {"n": len(lesser_known_updates(list(places.values())))})
        if args.review:
            review(manual, places, args.decisions)
        return

    from app.db import connect

    with connect() as conn:
        places, raw = db_input(conn, args.city)
        scored = score_pairs(raw, places)
        groups, manual = cluster(scored, places, decisions)
        report(places, scored, groups, manual, decisions)
        if args.review:
            review(manual, places, args.decisions)
            return
        if args.dry_run:
            print_stats("match lesser_known 바뀔 행", {"n": len(lesser_known_updates(list(places.values())))})
            return
        with conn.transaction(), conn.cursor() as cur:
            for g in groups:
                apply_merge(cur, merge_plan([places[x] for x in g]))
        places, raw = db_input(conn, args.city)
        updates = lesser_known_updates(list(places.values()))
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(LESSER_SQL, [(v, k) for k, v in updates])
        scored = score_pairs(raw, places)
        report(places, scored, *cluster(scored, places, decisions), decisions, label=" 병합 후")
        print_stats("match lesser_known 갱신", {"n": len(updates)})


if __name__ == "__main__":
    main()
