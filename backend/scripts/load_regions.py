"""D-087 전국 권역 적재: seed/jp_units.csv·jp_regions.csv·jp_region_units.csv → jp_unit·region·region_unit(0010 뒤, 0011 뒤).

  --dry-run            CSV 검사만(DB 없음): 출력 `units=… regions=… members=… primary_ok`, 문제가 있으면 목록 + 종료 코드 1
  (기본)               한 트랜잭션: jp_unit·region upsert, region_unit 지우고 다시, 표에서 빠진 region 행 지움(DB 쓰기, 민규 승인 후)
  --backfill-places    place.unit_code 채우기: geom 있는 장소는 N03(--n03)로, 갤러리 장소는 mymaps_row.unit_code 조인.
                       구글 캐시 좌표로는 배정하지 않는다(구글 좌표 유래 값을 영구 저장하지 않음 — 그런 장소는 NULL로 두고 수만 출력).
되돌리기: 설계 18절(`UPDATE mymaps_row/place SET unit_code = NULL` 뒤 region_unit·region·jp_unit 비우기).
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import jp_geo
from ingest_common import BACKEND, print_stats, run_db

SEED = BACKEND / "seed"
DATA = Path(r"C:\Users\lmg31\Desktop\ai여행루트\data")
LIMIT, RING_A = 90, 45
UNIT_COLS = ("code", "pref_code", "name_ja", "name_en", "gun_ja", "kind", "population", "size_band", "rep_lat", "rep_lng",
             "has_station", "landmass")

UNIT_SQL = f"""
INSERT INTO jp_unit ({", ".join(UNIT_COLS)}) VALUES ({", ".join(["%s"] * len(UNIT_COLS))})
ON CONFLICT (code) DO UPDATE SET {", ".join(f"{c} = EXCLUDED.{c}" for c in UNIT_COLS[1:])}"""
REGION_SQL = """
INSERT INTO region (code, hub_city, hub_unit, kind, round, hub_score) VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT (code) DO UPDATE SET hub_unit = EXCLUDED.hub_unit, kind = EXCLUDED.kind, round = EXCLUDED.round,
    hub_score = EXCLUDED.hub_score"""
MEMBER_SQL = "INSERT INTO region_unit (region, unit, ring, minutes, basis, is_primary) VALUES (%s, %s, %s, %s, %s, %s)"
GEOM_PLACES_SQL = """
SELECT id, ST_Y(geom::geometry), ST_X(geom::geometry) FROM place WHERE unit_code IS NULL AND geom IS NOT NULL"""
BACKFILL_GALLERY_SQL = """
UPDATE place p SET unit_code = m.unit_code
FROM mymaps_row m
WHERE m.place_id = p.id AND p.unit_code IS NULL AND m.unit_code IS NOT NULL"""
NULL_COUNT_SQL = "SELECT count(*) FROM place WHERE unit_code IS NULL"
CITY_DIFFERS_SQL = """
SELECT p.city, count(*) FROM place p
JOIN region_unit ru ON ru.unit = p.unit_code AND ru.is_primary
JOIN region r ON r.code = ru.region
WHERE r.hub_city <> p.city GROUP BY p.city ORDER BY p.city"""


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def validate(units: dict, regions: list[dict], members: list[dict], city_codes: set[str]) -> list[str]:
    """0010의 제약(주 권역 하나·0~90분·외래 키·hub_city)과 링 규칙(거점 단위 core 0분, 45분 이하 a, 그 밖 b)을 미리 본다."""
    msgs = []
    hub_of = {r["code"]: r["hub_unit"] for r in regions}
    for r in regions:
        if r["code"] not in city_codes:
            msgs.append(f"region {r['code']}: {r['code']} city 없음(0009·0011 city 행)")
        if r["hub_unit"] not in units:
            msgs.append(f"region {r['code']}: 거점 단위 {r['hub_unit']} 없음")
        if r["kind"] not in ("bundle", "new", "island"):
            msgs.append(f"region {r['code']}: kind {r['kind']}")
    primaries: dict[str, int] = {u: 0 for u in units}
    for m in members:
        key = f"{m['region']}/{m['unit']}"
        if m["region"] not in hub_of:
            msgs.append(f"{key}: 없는 region")
            continue
        if m["unit"] not in units:
            msgs.append(f"{key}: 없는 단위 {m['unit']}")
            continue
        mins = int(m["minutes"])
        if not 0 <= mins <= LIMIT:
            msgs.append(f"{key}: minutes {mins}(0~{LIMIT})")
        want = "core" if m["unit"] == hub_of[m["region"]] else "a" if mins <= RING_A else "b"
        if m["ring"] != want or (want == "core" and mins != 0):
            msgs.append(f"{key} ring {m['ring']} minutes {mins}(기대 {want})")
        if m["basis"] not in ("model", "timetable"):
            msgs.append(f"{key}: basis {m['basis']}")
        if m["is_primary"] == "true":
            primaries[m["unit"]] += 1
    msgs += [f"{u} 주 권역 {n}" for u, n in primaries.items() if n != 1]
    return msgs


def _unit_row(u: dict) -> tuple:
    return (u["code"], int(u["pref_code"]), u["name_ja"], u["name_en"] or None, u["gun_ja"] or None, u["kind"],
            int(u["population"]) if u["population"] else None, u["size_band"], float(u["rep_lat"]), float(u["rep_lng"]),
            u["has_station"] == "true", u["landmass"])


def load(conn, units: dict, regions: list[dict], members: list[dict]) -> dict:
    """한 트랜잭션: 단위 upsert → 권역 소속 지움 → 권역 upsert·빠진 권역 지움 → 소속 다시 넣기."""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany(UNIT_SQL, [_unit_row(u) for u in units.values()])
            conn.execute("DELETE FROM region_unit")
            cur.executemany(REGION_SQL, [(r["code"], r["code"], r["hub_unit"], r["kind"], int(r["round"]),
                                          float(r["hub_score"]) if r["hub_score"] else None) for r in regions])
            conn.execute("DELETE FROM region WHERE code <> ALL(%s)", ([r["code"] for r in regions],))
            cur.executemany(MEMBER_SQL, [(m["region"], m["unit"], m["ring"], int(m["minutes"]), m["basis"],
                                          m["is_primary"] == "true") for m in members])
    return {"units": len(units), "regions": len(regions), "members": len(members)}


def backfill_places(conn, index) -> dict:
    """geom 있는 장소 → index.unit_at, 갤러리 장소 → 핀의 unit_code. 남은 NULL 수와 도시별 'city ≠ 주 권역 거점' 수."""
    with conn.transaction():
        rows = conn.execute(GEOM_PLACES_SQL).fetchall()
        hits, miss = [], []
        for pid, lat, lng in rows:
            u = index.unit_at(lat, lng)
            (hits.append((u, pid)) if u else miss.append(pid))
        with conn.cursor() as cur:
            cur.executemany("UPDATE place SET unit_code = %s WHERE id = %s", hits)
        gallery = conn.execute(BACKFILL_GALLERY_SQL)
        still = conn.execute(NULL_COUNT_SQL).fetchone()[0]
        differs = dict(conn.execute(CITY_DIFFERS_SQL).fetchall())
    return {"geom_assigned": len(hits), "geom_unassigned": miss, "gallery_assigned": getattr(gallery, "rowcount", None),
            "still_null": still, "city_differs": differs}


def read_seed(seed: Path) -> tuple[dict, list[dict], list[dict], set[str]]:
    units = jp_geo.load_units_csv(seed / "jp_units.csv")
    regions = read_csv(seed / "jp_regions.csv")
    members = read_csv(seed / "jp_region_units.csv")
    cities = set(json.loads((seed / "cities.json").read_text(encoding="utf-8"))["cities"])
    return units, regions, members, cities


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--seed-dir", type=Path, default=SEED)
    p.add_argument("--dry-run", action="store_true", help="CSV 검사만(DB 없음)")
    p.add_argument("--backfill-places", action="store_true", help="place.unit_code 채우기(DB 쓰기)")
    p.add_argument("--n03", type=Path, default=DATA / "jp_open" / "N03")
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    units, regions, members, cities = read_seed(a.seed_dir)
    msgs = validate(units, regions, members, cities)
    if msgs:
        print(f"[regions] 문제 {len(msgs)}:\n  " + "\n  ".join(msgs[:50]))
        return 1
    print(f"[regions] units={len(units)} regions={len(regions)} members={len(members)} primary_ok")
    if a.dry_run:
        return 0
    if a.backfill_places:
        designated = {(int(u["pref_code"]), u["name_ja"]): c for c, u in units.items() if u["kind"] == "designated"}
        shapes = {c: s.geom for c, s in jp_geo.merge_units(jp_geo.iter_n03(a.n03), designated).items() if c in units}
        index = jp_geo.UnitIndex(shapes)
        out = {}
        run_db(lambda conn: out.update(backfill_places(conn, index)))
        print_stats("backfill", {k: (len(v) if isinstance(v, list) else v) for k, v in out.items()})
        if out["geom_unassigned"]:
            print("  N03 단위 밖(1 km 넘음) 장소: " + " ".join(out["geom_unassigned"][:30]))
        return 0
    out = {}
    run_db(lambda conn: out.update(load(conn, units, regions, members)))
    print_stats("load", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
