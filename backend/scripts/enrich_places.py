"""장소 보강 CSV → place 갱신 — S2b enrich_places(5_구현계획 S2b·A-3, 4_설계 정본 "데이터").

  python -X utf8 scripts/enrich_places.py --dry-run   → DB 없이 CSV 검증 + 필드별 채운 수·근거 분포
  python -X utf8 scripts/enrich_places.py             → place에 반영(한 트랜잭션, DB 변경이라 민규 승인 후)
  python -X utf8 scripts/enrich_places.py --city tokyo --dry-run   → seed/tokyo_enrich_places.csv, 도쿄 장소만 검사

CSV(seed/enrich_places.csv, 도쿄는 seed/tokyo_enrich_places.csv)는 Claude Code 구독 세션이 위키보이지 본문·일반 지식으로 채운다. 이 스크립트는 반영만 한다.
  열: id, theme, price_band, stay_min, closed_days, name_ko, area, basis, note
  빈 칸 = 그 필드는 건드리지 않음. closed_days는 "6;7"(ISO 1=월~7=일), "none" = 휴무 없음(빈 배열).
  basis = 채운 필드마다 근거 JSON: source(위키보이지 본문·내 지도 이름·Overture 이름) | knowledge(널리 알려진 일반 지식)
          | default(A-3 출처 기본값). 구글 영업시간·평점·주소는 근거로 쓰지 않는다.
  price_band [제안]: 1 = 1인 ¥1,500 이하(무료 포함), 2 = ¥5,000 이하, 3 = 그 이상. 본문에 가격이 있을 때만.
반영: 채운 필드만 SET, enrich_basis는 기존 값에 필드별로 덮어 합침, updated_at = now(). 그 도시(--city) 활성 장소가 아닌 id가 있으면
  전부 되돌린다(재실행해도 결과가 같다).
"""
import argparse
import csv
import json
import re
from collections import Counter

from ingest_common import CITY, add_city_arg, get_city, print_stats

CSV_PATH = get_city(CITY).seed_path("enrich_places.csv")
FIELDS = ("theme", "price_band", "stay_min", "closed_days", "name_ko", "area")
THEMES = ("sight", "food", "cafe")
BASIS_VALUES = ("source", "knowledge", "default")
ID_RE = re.compile(r"^pl_[a-z]+_[0-9a-f]{16}$")
NO_THEME_SQL = "SELECT id FROM place WHERE city = %s AND active AND theme IS NULL ORDER BY id"


class EnrichError(ValueError):
    pass


def _int(field, text, lo, hi):
    try:
        v = int(text)
    except ValueError:
        raise EnrichError(f"{field} 숫자 아님: {text!r}") from None
    if not lo <= v <= hi:
        raise EnrichError(f"{field} 범위({lo}~{hi}) 밖: {v}")
    return v


def _closed_days(text):
    if text == "none":
        return []
    days = [_int("closed_days", d.strip(), 1, 7) for d in text.split(";")]
    if len(set(days)) != len(days):
        raise EnrichError(f"closed_days 중복: {text!r}")
    return sorted(days)


def parse_row(r):
    """CSV 한 행 → {"id", "values": 채운 필드만, "basis"}. 잘못되면 EnrichError."""
    pid = (r.get("id") or "").strip()
    if not ID_RE.match(pid):
        raise EnrichError(f"id 형식 아님: {pid!r}")
    values = {}
    for f in FIELDS:
        text = (r.get(f) or "").strip()
        if not text:
            continue
        if f == "theme":
            if text not in THEMES:
                raise EnrichError(f"theme 값 아님: {text!r}")
            values[f] = text
        elif f == "price_band":
            values[f] = _int(f, text, 1, 3)
        elif f == "stay_min":
            values[f] = _int(f, text, 1, 1440)
        elif f == "closed_days":
            values[f] = _closed_days(text)
        else:
            values[f] = text
    try:
        basis = json.loads((r.get("basis") or "").strip() or "{}")
    except json.JSONDecodeError:
        raise EnrichError("basis JSON 아님") from None
    if not isinstance(basis, dict):
        raise EnrichError(f"basis JSON 객체 아님: {type(basis).__name__}")
    if set(basis) != set(values):
        raise EnrichError(f"basis 필드가 채운 필드와 다름: basis={sorted(basis)} 값={sorted(values)}")
    if bad := [v for v in basis.values() if v not in BASIS_VALUES]:
        raise EnrichError(f"basis 값 아님: {bad}")
    return {"id": pid, "values": values, "basis": basis}


def validate_rows(rows):
    """반환 (parsed, errors). 모든 행에 theme이 있어야 한다(테마 미정 0)."""
    parsed, errors, seen = [], [], set()
    for i, r in enumerate(rows, start=2):  # 머리글이 1행
        try:
            p = parse_row(r)
        except EnrichError as e:
            errors.append(f"{i}행 {r.get('id')}: {e}")
            continue
        if p["id"] in seen:
            errors.append(f"{i}행 {p['id']}: id 중복")
            continue
        seen.add(p["id"])
        if "theme" not in p["values"]:
            errors.append(f"{i}행 {p['id']}: theme 비어 있음(테마 미정)")
        parsed.append(p)
    return parsed, errors


def summarize(parsed):
    filled = {f: sum(f in p["values"] for p in parsed) for f in FIELDS}
    basis = {f: dict(Counter(p["basis"][f] for p in parsed if f in p["basis"])) for f in FIELDS}
    return {"rows": len(parsed), "themes": dict(Counter(p["values"].get("theme") for p in parsed)),
            "filled": filled, "basis": basis, "writes": sum(filled.values())}


def build_update(pid, values, basis, city=CITY):
    # 필드 이름은 FIELDS 안의 고정 값만. 빈 배열(휴무 없음)도 smallint[]로 들어가게 캐스트
    sets = [f"{f} = %s::smallint[]" if f == "closed_days" else f"{f} = %s" for f in FIELDS if f in values]
    sql = ("UPDATE place SET " + ", ".join(sets)
           + ", enrich_basis = COALESCE(enrich_basis, '{}'::jsonb) || %s::jsonb, updated_at = now()"
           + " WHERE city = %s AND active AND id = %s")  # 다른 도시 id는 '없는 id'로 → 전부 되돌림
    params = [values[f] for f in FIELDS if f in values] + [json.dumps(basis), city, pid]
    return sql, params


def apply_updates(cur, parsed, city=CITY):
    missing = []
    for p in parsed:
        cur.execute(*build_update(p["id"], p["values"], p["basis"], city))
        if cur.rowcount != 1:
            missing.append(p["id"])
    if missing:
        raise EnrichError(f"이 도시({city}) 활성 장소에 없는 id {len(missing)}개(전부 되돌림): {', '.join(missing)}")
    cur.execute(NO_THEME_SQL, (city,))
    if no_theme := [r[0] for r in cur.fetchall()]:  # CSV에 빠진 활성 장소가 있으면 끝 기준(테마 미정 0) 실패
        raise EnrichError(f"테마 없는 활성 장소 {len(no_theme)}개(전부 되돌림): {', '.join(no_theme)}")
    return len(parsed)


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:  # 엑셀로 저장한 BOM 파일도 읽음
        return list(csv.DictReader(f))


def print_summary(s):
    n = s["rows"] or 1
    print_stats("enrich 테마", s["themes"])
    for f in FIELDS:
        dist = " ".join(f"{k}={v}" for k, v in sorted(s["basis"][f].items()))
        print(f"  {f:<12} {s['filled'][f]:>3}/{s['rows']} ({s['filled'][f] / n:.0%})  근거: {dist or '-'}")
    print(f"[enrich] 쓸 필드 {s['writes']}개 · {s['rows']}행")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="DB 없이 CSV 검증과 집계만")
    ap.add_argument("--csv", default=None, help="보강 CSV(기본 seed/<도시 접두어>enrich_places.csv, 오사카는 접두어 없음)")
    add_city_arg(ap)
    args = ap.parse_args(argv)
    if args.csv is None:
        args.csv = str(get_city(args.city).seed_path("enrich_places.csv"))

    parsed, errors = validate_rows(read_csv(args.csv))
    if not parsed and not errors:
        errors.append("CSV에 행이 없음")
    for e in errors:
        print(f"[enrich] 오류 {e}")
    if errors:
        raise SystemExit(f"[enrich] CSV 검증 실패 {len(errors)}건 — DB는 건드리지 않음")
    print(f"[enrich] CSV 검증 통과 {len(parsed)}행")
    print_summary(summarize(parsed))
    if args.dry_run:
        return

    from ingest_common import run_db

    done = []

    def work(conn):
        with conn.cursor() as cur:
            done.append(apply_updates(cur, parsed, args.city))

    run_db(work)
    print_stats("enrich 결과", {"갱신_행": done[0]})  # 커밋된 뒤에만 출력


if __name__ == "__main__":
    main()
