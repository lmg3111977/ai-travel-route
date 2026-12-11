"""전국 권역(D-087) 시간 모델과 권역 생성 알고리즘 — 순수 함수(파일·DB·네트워크 없음). 설계 10·11절.

분 = a + 거리(km) / v. 같은 땅덩이면 한 번, 다른 땅덩이면 연결(link) 한 번만 거친다.
권역: 씨앗(묶음) → 강제 거점 → 덮이지 않은 단위 중 점수 최대를 거점으로 반복. 단위마다 주 권역 하나.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

LIMIT = 90          # 권역 경계(편도 분)
RING_A = 45
BOUNDARY = (75, 105)   # 시간표 확인 대상 모델 분 [조정] 설계 10.3 — 섬(연결 경유)도 105분 넘으면 대상 아님
MAIN_LANDMASSES = ("honshu", "hokkaido", "kyushu", "shikoku", "okinawa")
EARTH_KM = 6371.0
V_RANGE = (0.4, 2.0)
KIND_BONUS = {"special_wards": .5, "designated": .5, "core": .3, "special": .2, "city": .1}


@dataclass(frozen=True)
class TimeModel:
    a_rail: float
    v_rail: float
    a_bus: float
    v_bus: float


DEFAULT_MODEL = TimeModel(12.0, 1.0, 10.0, 0.55)   # [제안, 조정] 설계 10.1


@dataclass(frozen=True)
class Unit:
    code: str
    lat: float
    lng: float
    landmass: str
    has_station: bool
    population: int | None
    kind: str
    pins: int


@dataclass(frozen=True)
class Link:
    a: str
    b: str
    mode: str
    minutes: int


@dataclass(frozen=True)
class Hub:
    city: str
    unit: str
    lat: float
    lng: float
    point_name: str
    point_source: str


@dataclass
class BuildResult:
    regions: list[dict]
    members: list[dict]
    todo: list[dict]
    warnings: list[str]


def dist_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_KM * math.asin(min(1.0, math.sqrt(h)))


def _leg(m: TimeModel, d: float, rail: bool, with_a: bool) -> float:
    a, v = (m.a_rail, m.v_rail) if rail else (m.a_bus, m.v_bus)
    return (a if with_a else 0.0) + d / v


def minutes_between(m: TimeModel, hub: Hub, target: Unit, units: dict[str, Unit], links: Sequence[Link]) -> float:
    if target.code == hub.unit:
        return 0.0
    home = units[hub.unit].landmass
    if target.landmass == home:
        return _leg(m, dist_km(hub.lat, hub.lng, target.lat, target.lng), target.has_station, True)
    best = math.inf
    for ln in links:
        for x, y in ((ln.a, ln.b), (ln.b, ln.a)):
            ux, uy = units.get(x), units.get(y)
            if ux is None or uy is None or ux.landmass != home or uy.landmass != target.landmass:
                continue
            t = (_leg(m, dist_km(hub.lat, hub.lng, ux.lat, ux.lng), ux.has_station, True) + ln.minutes
                 + _leg(m, dist_km(uy.lat, uy.lng, target.lat, target.lng), target.has_station, False))
            best = min(best, t)
    return best


def _via_link(hub: Hub, target: Unit, units: dict[str, Unit]) -> bool:
    return target.landmass != units[hub.unit].landmass


def _lsq(samples: Sequence[tuple[float, float]]) -> tuple[float, float, float]:
    """minutes = a + s·d 최소제곱 → (a, v=1/s, 평균 절대 오차). s ≤ 0이면 v = inf."""
    n = len(samples)
    mx = sum(d for d, _ in samples) / n
    my = sum(t for _, t in samples) / n
    sxx = sum((d - mx) ** 2 for d, _ in samples)
    s = sum((d - mx) * (t - my) for d, t in samples) / sxx if sxx else 0.0
    a = my - s * mx
    mae = sum(abs(a + s * d - t) for d, t in samples) / n
    return a, (1 / s if s > 0 else math.inf), mae


def fit_model(samples: Sequence[tuple[float, bool, float]], min_n: int = 30) -> tuple[TimeModel, dict]:
    """samples = (거리 km, 버스 여부, 분). 방식마다 표본 min_n 미만이거나 v가 범위 밖이면 기본값."""
    info: dict = {"fallback": []}
    vals = {}
    for mode, bus, (a0, v0) in (("rail", False, (DEFAULT_MODEL.a_rail, DEFAULT_MODEL.v_rail)),
                                ("bus", True, (DEFAULT_MODEL.a_bus, DEFAULT_MODEL.v_bus))):
        pts = [(d, t) for d, b, t in samples if b == bus]
        entry = {"n": len(pts)}
        if len(pts) >= min_n:
            a, v, mae = _lsq(pts)
            entry.update(a=round(a, 3), v=round(v, 4) if math.isfinite(v) else None, mae=round(mae, 3))
            if V_RANGE[0] <= v <= V_RANGE[1]:
                vals[mode] = (a, v)
        if mode not in vals:
            vals[mode] = (a0, v0)
            info["fallback"].append(mode)
        info[mode] = entry
    return TimeModel(vals["rail"][0], vals["rail"][1], vals["bus"][0], vals["bus"][1]), info


def hub_score(u: Unit) -> float:
    return (math.log10(max(u.population or 0, 1)) + KIND_BONUS.get(u.kind, 0)
            + 0.5 * math.log10(1 + u.pins))


def _slug(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower().strip()
    s = re.sub(r"\s*\(.*?\)\s*", "", s)
    s = re.sub(r"[-\s](shi|machi|cho|mura|son|ku|city|town|village|prefecture)$", "", s)
    return re.sub(r"[^a-z]", "", s)


def region_code(name_en: str, pref_en: str, taken: set[str]) -> str:
    code = _slug(name_en)
    if not code:
        raise ValueError(f"영어 이름에서 코드를 못 만듦: {name_en!r}")
    if code in taken:
        code = code + _slug(pref_en)
        if code in taken:
            raise ValueError(f"권역 코드 겹침: {code}")
    return code


def _round_min(x: float) -> int:
    return int(math.floor(x + 0.5))


def build(units: dict[str, Unit], seeds: Sequence[Hub], m: TimeModel, links: Sequence[Link],
          hub_point_of: Callable[[str], Hub], name_en_of: Callable[[str], tuple[str, str]],
          overrides: dict[str, str] | None = None, checks: dict[tuple[str, str], int] | None = None,
          report: dict[tuple[str, str], str] | None = None, frozen: dict[str, tuple] | None = None,
          reserved: set[str] | None = None, fixed_codes: dict[str, str] | None = None) -> BuildResult:
    """권역 만들기(설계 11절). frozen = 단위 → (region, ring, minutes, basis)(11.7 고정 모드).
    reserved = 새 권역 코드로 쓰면 안 되는 이름(기존 city·출발 지점 코드).
    fixed_codes = 단위 → 권역 코드(고정 모드에서 앞 거점의 코드를 그대로 씀)."""
    overrides, checks, report, frozen = overrides or {}, checks or {}, report or {}, frozen or {}
    warnings: list[str] = []
    taken = set(reserved or ()) | {s.city for s in seeds}
    regions: list[dict] = []
    members: dict[tuple[str, str], dict] = {}   # (region, unit) → 행
    model_min: dict[tuple[str, str], float] = {}  # (hub_unit, unit) → 모델 분
    covered: set[str] = set(frozen)

    def add_region(hub: Hub, kind: str, rnd: int, score: float | None):
        regions.append({"code": hub.city, "hub_unit": hub.unit, "hub_lat": hub.lat, "hub_lng": hub.lng,
                        "hub_point_name_ja": hub.point_name, "hub_point_source": hub.point_source,
                        "kind": kind, "round": rnd, "hub_score": score})
        for code, u in units.items():
            est = minutes_between(m, hub, u, units, links)
            model_min[(hub.unit, code)] = est
            if code == hub.unit:
                mins, basis = 0, "model"
            elif (hub.unit, code) in checks:
                mins, basis = int(checks[(hub.unit, code)]), "timetable"
            elif math.isfinite(est):
                mins, basis = _round_min(est), "model"
            else:
                continue
            if mins > LIMIT:
                continue
            ring = "core" if code == hub.unit else "a" if mins <= RING_A else "b"
            members[(hub.city, code)] = {"region": hub.city, "unit": code, "ring": ring, "minutes": mins,
                                         "basis": basis, "is_primary": False}
            covered.add(code)

    def new_hub(code: str, rnd: int):
        if code in (fixed_codes or {}):
            city = fixed_codes[code]
        else:
            name_en, pref_en = name_en_of(code)
            city = region_code(name_en, pref_en, taken)
        taken.add(city)
        hub = replace(hub_point_of(code), city=city, unit=code)
        kind = "new" if units[code].landmass in MAIN_LANDMASSES else "island"
        add_region(hub, kind, rnd, round(hub_score(units[code]), 4))

    for s in seeds:
        add_region(s, "bundle", 0, None)
    hub_units = {r["hub_unit"] for r in regions}
    rnd = 0
    for code, action in overrides.items():
        if action == "force_hub" and code not in hub_units and code in units:
            rnd += 1
            new_hub(code, rnd)
            hub_units.add(code)
    while len(covered) < len(units):
        left = [c for c in units if c not in covered]
        allowed = [c for c in left if overrides.get(c) != "never_hub"]
        if not allowed:
            allowed = left
            warnings.append(f"never_hub만 남아 거점으로 씀: {' '.join(sorted(left))}")
        best = max(allowed, key=lambda c: (hub_score(units[c]), [-ord(ch) for ch in c]))
        rnd += 1
        new_hub(best, rnd)

    # 주 권역: 거점 단위는 자기 권역, 그 밖은 분 → round → 권역 코드
    round_of = {r["code"]: r["round"] for r in regions}
    hub_of_region = {r["code"]: r["hub_unit"] for r in regions}
    by_unit: dict[str, list[dict]] = {}
    for row in members.values():
        by_unit.setdefault(row["unit"], []).append(row)
    primary: dict[str, dict] = {}
    for code, rows in by_unit.items():
        primary[code] = min(rows, key=lambda r: (r["ring"] != "core", r["minutes"], round_of[r["region"]], r["region"]))
    for code, (reg, ring, mins, basis) in frozen.items():
        new = primary.get(code)
        if new is None or new["region"] != reg:
            warnings.append(f"frozen {code}: {reg} → {new['region'] if new else '-'}")
        chk = checks.get((hub_of_region.get(reg), code))
        if chk is not None and chk > LIMIT:
            warnings.append(f"frozen-over90 {code}: {reg} {chk}")
        row = {"region": reg, "unit": code, "ring": ring, "minutes": int(mins), "basis": basis, "is_primary": False}
        members[(reg, code)] = row
        primary[code] = row
    for row in primary.values():
        row["is_primary"] = True

    # 시간표 확인 대상
    city_of_hub = {r["hub_unit"]: r["code"] for r in regions}
    todo = []
    for (hu, code), est in model_min.items():
        if code == hu or not math.isfinite(est):
            continue
        reason = None
        rep = report.get((city_of_hub[hu], code))
        if rep is not None and (rep in ("a", "b", "hub")) != (est <= LIMIT):
            reason = "disagree"
        elif _via_link(Hub("", hu, 0, 0, "", ""), units[code], units) and 60 <= est <= BOUNDARY[1]:
            reason = "island"
        elif BOUNDARY[0] <= est <= BOUNDARY[1]:
            reason = "boundary"
        if reason:
            todo.append({"hub_unit": hu, "unit": code, "est_min": _round_min(est), "reason": reason,
                         "has_pins": units[code].pins > 0, "minutes": checks.get((hu, code))})

    member_rows = sorted(members.values(), key=lambda r: (round_of[r["region"]], r["region"], r["unit"]))
    return BuildResult(regions=regions, members=member_rows, todo=todo, warnings=warnings)
