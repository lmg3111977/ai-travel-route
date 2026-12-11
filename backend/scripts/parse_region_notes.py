"""보고서 노트 '시·군 커버리지' 표 → `seed/jp_report_judgments.csv`(D-087, 설계 10.1 계수 보정·10.3 불일치 대조).

    .venv\\Scripts\\python -X utf8 scripts\\parse_region_notes.py [--out seed\\jp_report_judgments.csv]

열: unit,hub_city,ring(hub|a|b|out),min_lo,min_hi,bus,source. 노트 값 대부분이 [추정]이라 보정·대조용으로만 쓴다.
단위 이름이 `seed/jp_units.csv`에 없는 줄은 건너뛰고 수와 표본을 출력한다.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import jp_geo

BACKEND = Path(__file__).resolve().parent.parent
SEED = BACKEND / "seed"
NOTES = BACKEND.parent / "설계" / "참고자료" / "딥리서치" / "research_notes" / "일본 전국 지역 묶음"
COLUMNS = ["unit", "hub_city", "ring", "min_lo", "min_hi", "bus", "source"]

# 노트가 cities.json name_ko와 다르게 부르는 거점
HUB_ALIASES = {"후지산": "kawaguchiko", "가와구치코": "kawaguchiko", "구사쓰": "kusatsu",
               "미야코지마": "miyakojima", "하카타": "fukuoka"}
PREFS_KO = ("홋카이도 아오모리 이와테 미야기 아키타 야마가타 후쿠시마 이바라키 도치기 군마 사이타마 지바 도쿄 가나가와 "
            "니가타 도야마 이시카와 후쿠이 야마나시 나가노 기후 시즈오카 아이치 미에 시가 교토 오사카 효고 나라 와카야마 "
            "돗토리 시마네 오카야마 히로시마 야마구치 도쿠시마 가가와 에히메 고치 후쿠오카 사가 나가사키 구마모토 오이타 "
            "미야자키 가고시마 오키나와").split()
SPLIT = re.compile(r"[·・、,，]")
NUM = re.compile(r"(\d+)\s*시간|(\d+)(?:\s*[~〜～\-]\s*(\d+))?")


def parse_minutes(basis: str) -> tuple[int, int] | None:
    m = NUM.search(basis)
    if not m:
        return None
    if m.group(1):
        h = int(m.group(1)) * 60
        return h, h
    lo = int(m.group(2))
    return lo, int(m.group(3)) if m.group(3) else lo


def parse_verdict(verdict: str, hubs_ko: dict[str, str]) -> tuple[str | None, str]:
    best = None   # (위치, -길이, 이름)
    for name in hubs_ko:
        i = verdict.find(name)
        if i >= 0 and (best is None or (i, -len(name)) < best[:2]):
            best = (i, -len(name), name)
    out_at = verdict.find("밖")
    if best is None or (0 <= out_at < best[0]):
        return None, "out"
    rest = verdict[best[0] - best[1]:]
    m = re.search(r"거점|근교\s*([AB])|\b([AB])\b", rest)
    if not m:
        return hubs_ko[best[2]], "out" if "밖" in rest else "a"
    if m.group(0) == "거점":
        return hubs_ko[best[2]], "hub"
    return hubs_ko[best[2]], (m.group(1) or m.group(2)).lower()


def _lookup(name: str, pref: int, by_name: dict[tuple[int, str], str]) -> str | None:
    name = name.strip()
    for cand in (name, name + "町", name + "村", name + "市"):
        if (pref, cand) in by_name:
            return by_name[(pref, cand)]
    return None


def expand_units(label: str, pref_code: int, by_name: dict[tuple[int, str], str],
                 by_gun: dict[tuple[int, str], list[str]] | None = None) -> list[str]:
    label = label.strip()
    if "23区" in label:
        return [jp_geo.TOKYO_WARDS]
    m = re.match(r"^(.+?)[(（](.+)[)）]$", label)
    if m:
        codes = [_lookup(n, pref_code, by_name) for n in SPLIT.split(m.group(2)) if n.strip()]
        if codes and all(codes):
            return codes
        label = m.group(1)
    code = _lookup(label, pref_code, by_name)
    if code:
        return [code]
    if label.endswith("郡") and by_gun and (pref_code, label) in by_gun:
        return list(by_gun[(pref_code, label)])
    return []


def circled_legend(text: str) -> dict[str, str]:
    m = re.search(r"판정 표기:([^\"]*)", text)
    if not m:
        return {}
    return dict(re.findall(r"([①-⑳])\s*([^\s①-⑳.,]+)", m.group(1)))


def pref_of_heading(heading: str) -> int | None:
    h = heading.lstrip("#").strip()
    for name, code in jp_geo.PREF_CODE.items():
        if name in h:
            return code
    for name, code in sorted(jp_geo.PREF_CODE.items(), key=lambda kv: -len(kv[0])):
        short = name if name == "北海道" else name[:-1]
        if short in h:
            return code
    for i, ko in enumerate(PREFS_KO):
        if h.startswith(ko):
            return i + 1
    if "振興局" in h:
        return 1
    return None


def hubs_ko() -> dict[str, str]:
    cities = json.loads((SEED / "cities.json").read_text(encoding="utf-8"))["cities"]
    out = {v["name_ko"]: code for code, v in cities.items()}
    out.update(HUB_ALIASES)
    return out


def parse_file(path: Path, hubs: dict[str, str], by_name, by_gun) -> tuple[list[dict], list[str]]:
    text = path.read_text(encoding="utf-8")
    start = text.find("## 시·군 커버리지")
    if start < 0:
        return [], []
    body = text[start:]
    legend = circled_legend(body)
    rows, skipped, pref = [], [], None
    for line in body.splitlines()[1:]:
        if line.startswith("## "):
            break
        if line.startswith("###"):
            pref = pref_of_heading(line)
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if len(cells) < 4 or cells[0] in ("단위", "") or set(cells[0]) <= set("-: "):
            continue
        label, _, verdict, basis = cells[:4]
        if pref is None:
            skipped.append(f"{path.name}: 현 모름 {label}")
            continue
        for k, v in legend.items():
            verdict = verdict.replace(k, v)
        units = expand_units(label, pref, by_name, by_gun)
        if not units:
            skipped.append(f"{path.name}: {pref} {label}")
            continue
        hub, ring = parse_verdict(verdict, hubs)
        mins = (0, 0) if ring == "hub" else parse_minutes(basis)
        bus = "true" if ("버스" in basis or "バス" in basis) else "false"
        for u in units:
            rows.append({"unit": u, "hub_city": hub or "", "ring": ring,
                         "min_lo": "" if mins is None else mins[0], "min_hi": "" if mins is None else mins[1],
                         "bus": bus, "source": path.name})
    return rows, skipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--notes", type=Path, default=NOTES)
    ap.add_argument("--units", type=Path, default=SEED / "jp_units.csv")
    ap.add_argument("--out", type=Path, default=SEED / "jp_report_judgments.csv")
    a = ap.parse_args(argv)
    units = jp_geo.load_units_csv(a.units)
    by_name = {(int(u["pref_code"]), u["name_ja"]): c for c, u in units.items()}
    by_name[(13, "東京23区")] = jp_geo.TOKYO_WARDS
    by_gun: dict[tuple[int, str], list[str]] = {}
    for c, u in units.items():
        if u["gun_ja"]:
            by_gun.setdefault((int(u["pref_code"]), u["gun_ja"]), []).append(c)
    hubs = hubs_ko()
    rows, skipped, seen = [], [], set()
    for f in sorted(a.notes.glob("0*.md")):
        r, s = parse_file(f, hubs, by_name, by_gun)
        skipped += s
        for row in r:
            key = (row["unit"], row["hub_city"])
            if key not in seen:
                seen.add(key)
                rows.append(row)
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    rings = {k: sum(1 for r in rows if r["ring"] == k) for k in ("hub", "a", "b", "out")}
    print(f"rows={len(rows)} units={len({r['unit'] for r in rows})} rings={rings} skipped={len(skipped)}")
    for s in skipped[:60]:
        print("skipped", s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
