"""오사카 장소 지문(설계 16절, 읽기 전용): 이번 작업 전부터 있던 오사카 장소의 서비스 값이 안 바뀌었는지 DB 쓰기 단계마다 확인한다.

  --save <csv>                       지금 값의 장소별·열별 md5(값 자체는 남기지 않음 — 구글 좌표·이름 글자 없음)를 쓴다.
                                     출력 `osaka places=<n> city=<md5> cache=<n>`
  --compare <앞 csv> --base <기준 csv>  지금 값을 앞 파일과 장소·열별로 대조. 기준 파일(작업 14 앞에 한 번 만든 것)에 있던 장소만
                                     same·allowed(커뮤니티 픽 표시로 허용된 열만 바뀜)·unexpected·gone으로 판정하고, 기준에 없던
                                     장소(이번에 만든 장소)는 new·new_changed로만 센다. unexpected·gone이 있거나 city 행이 다르면 종료 코드 1.
                                     캐시(place_geo_cache) 차이는 따로 세고 멈춤 조건이 아니다(매일 작업이 재조회·만료로 바꿈).
DB는 읽기 전용 트랜잭션으로만 읽는다. 파일은 data/(git 제외)에 둔다.
"""
import argparse
import csv
import sys
from pathlib import Path

COLS = ("active", "theme", "is_community_pick", "lesser_known", "in_wikivoyage", "google_place_id", "geom",
        "coord_source", "origin", "merged_into", "name_ja", "name_en", "name_ko", "area", "price_band",
        "stay_min", "closed_days", "enrich_basis", "embedding", "place_text")
# 설계 16절 4번 허용 변경: 새 핀과 같은 구글 장소라 커뮤니티 픽이 된 장소(MARK_COMMUNITY_SQL·병합의 남는 행)와 그 다시 임베딩
ALLOWED_MARK_COLS = ("is_community_pick", "lesser_known", "geom", "coord_source", "google_place_id", "name_ja", "name_en", "embedding")
NULL = "'<null>'"
_PLAIN = [c for c in COLS if c not in ("embedding", "place_text")]
FINGERPRINT_SQL = (
    "SELECT p.id, "
    + ", ".join(f"md5(coalesce(p.{c}::text, {NULL})) AS {c}" for c in _PLAIN)
    + f", md5(coalesce(p.embedding::text, {NULL}) || '|' || coalesce(p.embedding_model, {NULL})) AS embedding"
    + ", md5(coalesce((SELECT string_agg(t.source || '|' || t.lang || '|' || t.body, E'\\n' ORDER BY t.source, t.lang)"
    + f" FROM place_text t WHERE t.place_id = p.id), {NULL})) AS place_text"
    + ", p.is_community_pick::text AS is_community_pick_value"
    + " FROM place p WHERE p.city = 'osaka' ORDER BY p.id")
CACHE_FINGERPRINT_SQL = (
    "SELECT p.id, md5(g.google_place_id || '|' || g.lat::text || '|' || g.lng::text) FROM place p"
    " JOIN place_geo_cache g ON g.google_place_id = p.google_place_id WHERE p.city = 'osaka'")
CITY_FINGERPRINT_SQL = "SELECT md5(row_to_json(c)::text) FROM city c WHERE c.code = 'osaka'"
CITY_KEY = "__city__"
EXTRA = ("cache", "is_community_pick_value")


def snapshot() -> dict:
    """{CITY_KEY: {"city": md5}, 장소 id: {열: md5, cache: md5|"", is_community_pick_value: "true"|"false"}}."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app.db import connect

    with connect() as conn:
        conn.read_only = True
        with conn.transaction():
            rows = conn.execute(FINGERPRINT_SQL).fetchall()
            cache = dict(conn.execute(CACHE_FINGERPRINT_SQL).fetchall())
            city = conn.execute(CITY_FINGERPRINT_SQL).fetchone()
    out = {CITY_KEY: {"city": city[0] if city else ""}}
    for r in rows:
        pid, *vals, pick = r
        out[pid] = {**dict(zip(COLS, vals)), "cache": cache.get(pid, ""), "is_community_pick_value": pick}
    return out


def write_file(path: Path, snap: dict) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["id", *COLS, *EXTRA, "city"], lineterminator="\n")
        w.writeheader()
        w.writerow({"id": CITY_KEY, "city": snap[CITY_KEY]["city"]})
        for pid, row in snap.items():
            if pid != CITY_KEY:
                w.writerow({"id": pid, **row})


def read_file(path: Path) -> dict:
    out = {}
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out[r["id"]] = {"city": r["city"]} if r["id"] == CITY_KEY else {k: r[k] for k in (*COLS, *EXTRA)}
    return out


def _changed(a: dict, b: dict) -> list[str]:
    return [c for c in COLS if a[c] != b[c]]


def compare(base: dict, before: dict, now: dict) -> dict:
    same, allowed, unexpected, gone = 0, [], [], []
    for pid, b in base.items():
        if pid == CITY_KEY:
            continue
        if pid not in now:
            gone.append(pid)
            continue
        cols = _changed(before.get(pid, b), now[pid])
        if not cols:
            same += 1
        elif (b["is_community_pick_value"] == "false" and now[pid]["is_community_pick_value"] == "true"
              and set(cols) <= set(ALLOWED_MARK_COLS)):
            allowed.append((pid, cols))
        else:
            unexpected.append((pid, cols))
    new = sorted(p for p in now if p != CITY_KEY and p not in base)
    new_changed = [p for p in new if p not in before or _changed(before[p], now[p])]
    cache_diff = sum(1 for p in now if p != CITY_KEY and p in before and before[p]["cache"] != now[p]["cache"])
    return {"same": same, "allowed": allowed, "unexpected": unexpected, "gone": sorted(gone), "new": new,
            "new_changed": new_changed, "city_same": before[CITY_KEY]["city"] == now[CITY_KEY]["city"], "cache_diff": cache_diff}


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--save", type=Path)
    g.add_argument("--compare", type=Path)
    p.add_argument("--base", type=Path)
    a = p.parse_args(argv)
    if a.compare and not a.base:
        p.error("--compare에는 --base(기준 파일)가 필요")
    return a


def main(argv=None) -> int:
    a = parse_args(argv)
    now = snapshot()
    places = [p for p in now if p != CITY_KEY]
    if a.save:
        write_file(a.save, now)
        print(f"osaka places={len(places)} city={now[CITY_KEY]['city']} cache={sum(1 for p in places if now[p]['cache'])}")
        return 0
    base = read_file(a.base)
    r = compare(base, read_file(a.compare), now)
    print(f"osaka base={len(base) - 1} same={r['same']} allowed={len(r['allowed'])} unexpected={len(r['unexpected'])} "
          f"gone={len(r['gone'])} new={len(r['new'])} new_changed={len(r['new_changed'])} "
          f"city={'same' if r['city_same'] else 'diff'} cache_diff={r['cache_diff']}")
    for kind in ("allowed", "unexpected"):
        for pid, cols in r[kind]:
            print(f"  {kind} {pid} {','.join(cols)}")
    for pid in r["gone"]:
        print(f"  gone {pid}")
    if r["new"]:
        print("  new " + " ".join(r["new"]))
    return 1 if r["unexpected"] or r["gone"] or not r["city_same"] else 0


if __name__ == "__main__":
    sys.exit(main())
