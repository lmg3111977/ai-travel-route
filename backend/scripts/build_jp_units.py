"""전국 단위 표 `seed/jp_units.csv` 만들기(D-087, 설계 9절). DB·네트워크 없음.

    .venv\\Scripts\\python -X utf8 scripts\\build_jp_units.py --n03 <N03 shp나 폴더> --n02 <N02 Station.shp>
        --pop <census2020_pop.csv> --wikidata <wikidata_muni.csv> [--class seed\\jp_city_class.csv] [--out seed\\jp_units.csv]

인구 코드가 안 맞는 단위가 있으면 목록을 내고 종료 코드 1(옛 코드는 `seed/jp_unit_code_map.csv` old_code,new_code로 합산).
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

from shapely import STRtree
from shapely.geometry import Point

import jp_geo

BACKEND = Path(__file__).resolve().parent.parent
SEED = BACKEND / "seed"
COLUMNS = ["code", "pref_code", "name_ja", "name_en", "gun_ja", "kind", "population", "size_band",
           "rep_lat", "rep_lng", "rep_source", "has_station", "landmass"]


def read_class(path: Path) -> tuple[dict[tuple[int, str], str], dict[str, str]]:
    designated, kind = {}, {}
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            kind[r["code"]] = r["kind"]
            if r["kind"] == "designated":
                designated[(int(r["pref_code"]), r["name_ja"])] = r["code"]
    return designated, kind


def read_pop(path: Path, code_map: Path) -> dict[str, int]:
    pop: dict[str, int] = {}
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            pop[r["code"]] = int(r["population"])
    if code_map.exists():
        with open(code_map, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                pop[r["new_code"]] = pop.get(r["new_code"], 0) + pop.get(r["old_code"], 0)
    return pop


POINT = re.compile(r"Point\(\s*([-0-9.eE]+)\s+([-0-9.eE]+)\s*\)")


def read_wikidata(path: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            code5 = r["code"][:5]
            m = POINT.search(r.get("coord") or "")
            row = {"ja": r.get("ja") or "", "en": r.get("en") or "",
                   "lng": float(m.group(1)) if m else None, "lat": float(m.group(2)) if m else None}
            if code5 not in out or (out[code5]["lat"] is None and row["lat"] is not None):
                out[code5] = row
    return out


def unit_kind(code: str, name: str, class_kind: dict[str, str]) -> str:
    if code == jp_geo.TOKYO_WARDS:
        return "special_wards"
    if code in class_kind:
        return class_kind[code]
    return {"市": "city", "町": "town", "村": "village"}.get(name[-1:], "city")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n03", nargs="+", type=Path, required=True)
    ap.add_argument("--n02", type=Path, required=True)
    ap.add_argument("--pop", type=Path, required=True)
    ap.add_argument("--wikidata", type=Path, required=True)
    ap.add_argument("--class", dest="cls", type=Path, default=SEED / "jp_city_class.csv")
    ap.add_argument("--code-map", type=Path, default=SEED / "jp_unit_code_map.csv")
    ap.add_argument("--out", type=Path, default=SEED / "jp_units.csv")
    a = ap.parse_args(argv)

    designated, class_kind = read_class(a.cls)
    rows = [r for p in a.n03 for r in jp_geo.iter_n03(p)]
    units = jp_geo.merge_units(rows, designated)
    pop = read_pop(a.pop, a.code_map)
    missing = sorted(c for c in units if c not in pop)
    if missing:
        for c in missing:
            print(f"pop_missing {c} {units[c].name_ja}")
        print(f"인구 코드가 안 맞는 단위 {len(missing)}개 — seed/jp_unit_code_map.csv(old_code,new_code)로 합산하세요")
        return 1
    wd = read_wikidata(a.wikidata)
    stations = STRtree([g for _, _, g in jp_geo.station_points(a.n02)])

    rep: dict[str, tuple[float, float]] = {}
    rep_source: dict[str, str] = {}
    wd_missing = []
    for c, u in units.items():
        w = wd.get(c)
        if w is None:
            wd_missing.append(c)
        if w and w["lat"] is not None and u.geom.intersects(Point(w["lng"], w["lat"])):
            rep[c], rep_source[c] = (w["lat"], w["lng"]), "wikidata"
        else:
            p = u.geom.representative_point()
            rep[c], rep_source[c] = (p.y, p.x), "polygon"
    lm = jp_geo.landmasses({c: u.geom for c, u in units.items()}, rep)

    out_rows = []
    for c in sorted(units):
        u = units[c]
        kind = unit_kind(c, u.name_ja, class_kind)
        w = wd.get(c) or {}
        out_rows.append({
            "code": c, "pref_code": u.pref_code, "name_ja": u.name_ja, "name_en": w.get("en", ""),
            "gun_ja": u.gun_ja or "", "kind": kind, "population": pop[c],
            "size_band": jp_geo.size_band(kind, pop[c]),
            "rep_lat": f"{rep[c][0]:.6f}", "rep_lng": f"{rep[c][1]:.6f}", "rep_source": rep_source[c],
            "has_station": "true" if jp_geo.has_station(u.geom, stations) else "false",
            "landmass": lm[c],
        })
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(out_rows)
    kinds = dict(sorted(Counter(r["kind"] for r in out_rows).items()))
    print(f"units={len(out_rows)} kinds={kinds} pop_missing=0 wikidata_missing={len(wd_missing)} "
          f"landmasses={len(set(lm.values()))}")
    if wd_missing:
        print("wikidata_missing " + " ".join(f"{c}:{units[c].name_ja}" for c in sorted(wd_missing)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
