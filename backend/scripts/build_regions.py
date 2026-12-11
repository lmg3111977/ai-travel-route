"""전국 권역 CSV 만들기(D-087, 설계 10·11절). DB·네트워크 없음.

    .venv\\Scripts\\python -X utf8 scripts\\build_regions.py --n02 <N02 Station.shp> --s12 <S12 shp> [--n03 <N03>] [--freeze-pinned]

읽는 것(seed/): jp_units.csv · jp_unit_pins.csv · jp_report_judgments.csv · jp_links.csv · jp_hub_overrides.csv ·
cities.json(씨앗 = jp_hub_names.csv의 새 거점을 뺀 48곳, jp_geo.seed_cities) · (있으면) jp_time_checks.csv의 확인 값 · jp_unit_name_en.csv(code,name_en — Wikidata 영어 이름 덮어쓰기).
쓰는 것: jp_regions.csv · jp_region_units.csv · jp_time_checks.csv(확인 값 보존) · jp_time_model.json ·
검토 지도 `data/jp_open/regions_map.html`(git 제외).
--freeze-pinned(설계 11.7): 지금 jp_regions.csv의 거점을 모두 강제 거점으로 두고, 핀 있는 단위의 주 권역 행을 고정한다.
"""
from __future__ import annotations

import argparse
import colorsys
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

from shapely import STRtree

import jp_geo
import region_model as rm

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
DATA = Path(r"C:\Users\lmg31\Desktop\ai여행루트\data")
DEFAULT_N03 = DATA / "jp_open" / "N03"
DEFAULT_MAP = DATA / "jp_open" / "regions_map.html"

REGION_COLS = ["code", "name_ko", "hub_unit", "hub_lat", "hub_lng", "hub_point_name_ja", "hub_point_source",
               "kind", "round", "hub_score"]
MEMBER_COLS = ["region", "unit", "ring", "minutes", "basis", "is_primary"]
CHECK_COLS = ["hub_unit", "unit", "est_min", "reason", "has_pins", "minutes", "mode", "source_url", "checked_on"]
SEED_START = {"osaka": "umeda", "tokyo": "tokyo"}       # 설계 10.4: 보고서 대표역
MIYAKO = ("miyakojima", "47214", "미야코지마")            # 보류였던 묶음(설계 11.1)
PREF_EN = ("Hokkaido Aomori Iwate Miyagi Akita Yamagata Fukushima Ibaraki Tochigi Gunma Saitama Chiba Tokyo "
           "Kanagawa Niigata Toyama Ishikawa Fukui Yamanashi Nagano Gifu Shizuoka Aichi Mie Shiga Kyoto Osaka Hyogo "
           "Nara Wakayama Tottori Shimane Okayama Hiroshima Yamaguchi Tokushima Kagawa Ehime Kochi Fukuoka Saga "
           "Nagasaki Kumamoto Oita Miyazaki Kagoshima Okinawa").split()
JA = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, cols: list[str], rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _b(v: bool) -> str:
    return "true" if v else "false"


def seed_point_name(city: str, key: str) -> str:
    """시드 거점점의 일본어 이름(note_parser 지명 사전에서 역 이름 우선)."""
    try:
        from app.note_parser import CITY_AREAS
        names = CITY_AREAS.get(city, {}).get(key, ())
    except Exception:   # 시험용 작은 세계 등 앱을 못 읽어도 거점점 이름만 빔
        names = ()
    ja = [n for n in names if JA.search(n)]
    return next((n for n in ja if n.endswith("駅")), ja[0] if ja else key)


def office_name(name_ja: str) -> str:
    return name_ja + ("役所" if name_ja.endswith("市") or name_ja == jp_geo.TOKYO_WARDS_NAME else "役場")


class HubPoints:
    """새 거점점(설계 10.4): 단위와 닿는 S12 역 중 승하차 최대 → N02 역 중 대표점에 가장 가까운 역 → 대표점."""

    def __init__(self, shapes: dict, units: dict[str, dict], n02: Path, s12: Path):
        self.shapes, self.units = shapes, units
        self.s12 = jp_geo.station_points(s12)
        self.s12_pax = jp_geo.s12_passengers(s12)
        self.s12_tree = STRtree([g for _, _, g in self.s12])
        self.n02 = jp_geo.station_points(n02)
        self.n02_tree = STRtree([g for _, _, g in self.n02])

    def __call__(self, code: str) -> rm.Hub:
        u, geom = self.units[code], self.shapes[code]
        hit = [k for k in self.s12_tree.query(geom, predicate="intersects") if self.s12_pax[k] > 0]   # 0 = 폐지·자료 없음
        if hit:
            i = max(hit, key=lambda k: (self.s12_pax[k], -k))
            name, pt, _ = self.s12[i]
            return rm.Hub("", code, round(pt.y, 6), round(pt.x, 6), name + "駅", "s12")
        hit = self.n02_tree.query(geom, predicate="intersects")
        lat, lng = float(u["rep_lat"]), float(u["rep_lng"])
        if len(hit):
            i = min(hit, key=lambda k: (jp_geo.dist_m(lat, lng, self.n02[k][1].y, self.n02[k][1].x), k))
            name, pt, _ = self.n02[i]
            return rm.Hub("", code, round(pt.y, 6), round(pt.x, 6), name + "駅", "n02")
        return rm.Hub("", code, lat, lng, office_name(u["name_ja"]), "office")


def seed_hubs(cities: dict, index: jp_geo.UnitIndex, units: dict[str, dict]) -> tuple[list[rm.Hub], dict[str, str]]:
    hubs, names = [], {}
    for code, c in cities.items():
        sp = c["start_points"]
        key = SEED_START.get(code, next(iter(sp)))
        lat, lng = sp[key]["lat"], sp[key]["lng"]
        unit = index.unit_at(lat, lng)
        if unit is None:
            raise SystemExit(f"씨앗 {code} 거점점({lat}, {lng})이 어느 단위에도 안 듦")
        hubs.append(rm.Hub(code, unit, lat, lng, seed_point_name(code, key), "seed"))
        names[code] = c["name_ko"]
    city, unit, name_ko = MIYAKO
    if city not in cities and unit in units:
        u = units[unit]
        hubs.append(rm.Hub(city, unit, float(u["rep_lat"]), float(u["rep_lng"]), office_name(u["name_ja"]), "office"))
        names[city] = name_ko
    return hubs, names


FIT_MAX_KM = 60   # [조정] 보고서는 90분 안 판정만 분이 있어, 먼 쌍은 빠른 것만 남음(잘림 편향 — 기울기가 눕고 절편이 부풂)


def fit_samples(judg: list[dict], seeds: list[rm.Hub], units: dict[str, dict]) -> list[tuple[float, bool, float]]:
    """보고서 판정 중 근교 A·B(거점·밖 제외), 분이 있고 같은 땅덩이이며 FIT_MAX_KM 안인 쌍 → (거리 km, 버스, 가운데 분)."""
    by_city = {h.city: h for h in seeds}
    out = []
    for r in judg:
        h = by_city.get(r["hub_city"])
        u = units.get(r["unit"])
        if h is None or u is None or r["ring"] not in ("a", "b") or not r["min_lo"]:
            continue
        if u["landmass"] != units[h.unit]["landmass"] or r["unit"] == h.unit:
            continue
        d = rm.dist_km(h.lat, h.lng, float(u["rep_lat"]), float(u["rep_lng"]))
        if d >= FIT_MAX_KM:
            continue
        out.append((d, r["bus"] == "true", (int(r["min_lo"]) + int(r["min_hi"])) / 2))
    return out


def render_map(path: Path, units: dict[str, dict], regions: list[dict], members: list[dict]) -> None:
    prim = {m["unit"]: m["region"] for m in members if m["is_primary"]}

    def color(code: str) -> str:
        h = int(hashlib.md5(code.encode()).hexdigest()[:6], 16) / 0xFFFFFF
        r, g, b = colorsys.hls_to_rgb(h, 0.45, 0.75)
        return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"

    def xy(lat: float, lng: float) -> tuple[float, float]:
        return (lng - 122.5) * 40, (46.0 - lat) * 48

    dots = []
    for code, u in units.items():
        x, y = xy(float(u["rep_lat"]), float(u["rep_lng"]))
        reg = prim.get(code, "")
        dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.2" fill="{color(reg)}"><title>{u["name_ja"]} → {reg}</title></circle>')
    for r in regions:
        x, y = xy(float(r["hub_lat"]), float(r["hub_lng"]))
        dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{color(r["code"])}" stroke="#000" stroke-width="1">'
                    f'<title>{r["code"]} ({r["kind"]}, round {r["round"]}) {r["hub_point_name_ja"]}</title></circle>')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {24 * 40} {22 * 48}" width="100%">{"".join(dots)}</svg>'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("<!doctype html><meta charset=\"utf-8\"><title>전국 권역 검토 지도</title>"
                    f"<body style=\"margin:0;background:#fff\">{svg}</body>", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n02", type=Path, required=True)
    ap.add_argument("--s12", type=Path, required=True)
    ap.add_argument("--n03", type=Path, nargs="+", default=[DEFAULT_N03])
    ap.add_argument("--seed-dir", type=Path, default=BACKEND / "seed")
    ap.add_argument("--map-out", type=Path, default=DEFAULT_MAP)
    ap.add_argument("--freeze-pinned", action="store_true")
    a = ap.parse_args(argv)
    seed = a.seed_dir

    units = jp_geo.load_units_csv(seed / "jp_units.csv")
    for r in read_csv(seed / "jp_unit_name_en.csv"):
        if r["code"] in units:
            units[r["code"]]["name_en"] = r["name_en"]
    pins = {r["unit"]: int(r["pins"]) for r in read_csv(seed / "jp_unit_pins.csv")}
    designated = {(int(u["pref_code"]), u["name_ja"]): c for c, u in units.items() if u["kind"] == "designated"}
    shapes = {c: s.geom for c, s in jp_geo.merge_units(
        (r for p in a.n03 for r in jp_geo.iter_n03(p)), designated).items() if c in units}
    missing = sorted(set(units) - set(shapes))
    if missing:
        raise SystemExit(f"N03에 없는 단위 {missing[:10]}…({len(missing)})")
    index = jp_geo.UnitIndex(shapes)
    cities = jp_geo.seed_cities(seed)   # 새 거점(작업 9)은 생성 결과라 씨앗·예약 이름에서 뺀다
    seeds, names_ko = seed_hubs(cities, index, units)

    model_units = {c: rm.Unit(c, float(u["rep_lat"]), float(u["rep_lng"]), u["landmass"], u["has_station"] == "true",
                              int(u["population"]) if u["population"] else None, u["kind"], pins.get(c, 0))
                   for c, u in units.items()}
    links = [rm.Link(r["unit_a"], r["unit_b"], r["mode"], int(r["minutes"])) for r in read_csv(seed / "jp_links.csv")]
    judg = read_csv(seed / "jp_report_judgments.csv")
    report = {(r["hub_city"], r["unit"]): r["ring"] for r in judg if r["hub_city"]}
    model, info = rm.fit_model(fit_samples(judg, seeds, units))
    old_checks = read_csv(seed / "jp_time_checks.csv")
    checks = {(r["hub_unit"], r["unit"]): int(r["minutes"]) for r in old_checks if r.get("minutes")}
    overrides = {r["unit"]: r["action"] for r in read_csv(seed / "jp_hub_overrides.csv")}

    frozen, fixed = None, {}
    if a.freeze_pinned:
        prev = [r for r in read_csv(seed / "jp_regions.csv") if r["kind"] != "bundle"]
        prev.sort(key=lambda r: int(r["round"]))
        forced = {r["hub_unit"]: "force_hub" for r in prev}
        fixed = {r["hub_unit"]: r["code"] for r in prev}
        overrides = {**forced, **{k: v for k, v in overrides.items() if k not in forced}}
        frozen = {m["unit"]: (m["region"], m["ring"], int(m["minutes"]), m["basis"])
                  for m in read_csv(seed / "jp_region_units.csv")
                  if m["is_primary"] == "true" and pins.get(m["unit"], 0) > 0}

    def name_en_of(code: str) -> tuple[str, str]:
        en = units[code]["name_en"]
        if not en:
            raise SystemExit(f"새 거점 {code} {units[code]['name_ja']}의 영어 이름이 없음 — "
                             f"seed/jp_unit_name_en.csv(code,name_en)에 채우고 다시 돌리세요")
        return en, PREF_EN[int(units[code]["pref_code"]) - 1]

    reserved = set(cities) | {k for c in cities.values() for k in c["start_points"]} | {MIYAKO[0]}
    hub_points = HubPoints(shapes, units, a.n02, a.s12)
    res = rm.build(model_units, seeds, model, links, hub_points, name_en_of, overrides=overrides, checks=checks,
                   report=report, frozen=frozen, reserved=reserved, fixed_codes=fixed)

    regions = [{**r, "name_ko": names_ko.get(r["code"], ""), "hub_score": "" if r["hub_score"] is None else r["hub_score"]}
               for r in res.regions]
    write_csv(seed / "jp_regions.csv", REGION_COLS, regions)
    write_csv(seed / "jp_region_units.csv", MEMBER_COLS, [{**m, "is_primary": _b(m["is_primary"])} for m in res.members])

    keep = {(r["hub_unit"], r["unit"]): r for r in old_checks}
    rows = {}
    for t in res.todo:
        k = (t["hub_unit"], t["unit"])
        old = keep.get(k, {})
        rows[k] = {"hub_unit": k[0], "unit": k[1], "est_min": t["est_min"], "reason": t["reason"],
                   "has_pins": _b(t["has_pins"]), "minutes": old.get("minutes", ""), "mode": old.get("mode", ""),
                   "source_url": old.get("source_url", ""), "checked_on": old.get("checked_on", "")}
    for k, old in keep.items():          # 확인 값이 든 행은 대상에서 빠져도 남긴다
        if k not in rows and old.get("minutes"):
            rows[k] = old
    write_csv(seed / "jp_time_checks.csv", CHECK_COLS,
              sorted(rows.values(), key=lambda r: (r["has_pins"] != "true", r["hub_unit"], r["unit"])))
    (seed / "jp_time_model.json").write_text(json.dumps(
        {"model": {"a_rail": round(model.a_rail, 3), "v_rail": round(model.v_rail, 4),
                   "a_bus": round(model.a_bus, 3), "v_bus": round(model.v_bus, 4)}, "fit": info},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    render_map(a.map_out, units, regions, res.members)

    kinds = {k: sum(1 for r in regions if r["kind"] == k) for k in ("bundle", "new", "island")}
    prim = {m["unit"] for m in res.members if m["is_primary"]}
    print(f"regions={len(regions)} {kinds} units_without_primary={len(set(units) - prim)}")
    for mode in ("rail", "bus"):
        e = info[mode]
        a_, v_ = (model.a_rail, model.v_rail) if mode == "rail" else (model.a_bus, model.v_bus)
        print(f"fit {mode} a={a_:.2f} v={v_:.3f} n={e['n']} mae={e.get('mae', '-')} "
              f"{'(기본값)' if mode in info['fallback'] else ''}")
    todo = res.todo
    cnt = {k: sum(1 for t in todo if t["reason"] == k) for k in ("boundary", "disagree", "island")}
    pinned = {k: sum(1 for t in todo if t["reason"] == k and t["has_pins"]) for k in cnt}
    print(f"todo boundary={cnt['boundary']} disagree={cnt['disagree']} island={cnt['island']} (has_pins {pinned})")
    for w in res.warnings:
        print("warning", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
