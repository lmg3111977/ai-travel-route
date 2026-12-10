"""영어 위키보이지 도시(본 문서 + 구별 하위 문서, 예: Osaka/…·Tokyo/…) wikitext → place + place_text.

  python scripts/ingest_wikivoyage.py --dry-run   → MediaWiki API에서 받아 파싱, DB 없이 행 수만
  python scripts/ingest_wikivoyage.py             → DATABASE_URL로 upsert
  python scripts/ingest_wikivoyage.py --city tokyo --dry-run   → 도쿄(Tokyo + Tokyo/ 하위 문서)

see/eat/drink 목록(틀 {{see}}·{{eat}}·{{drink}}·{{listing|type=…}})만 읽는다. 좌표가 있으면 오픈 좌표로 geom에 넣는다.
본문은 CC BY-SA 4.0(A-13). upsert 키는 wikidata QID, 없으면 "문서 URL#정규화 이름"(4_설계 다각도 5번).
"""
import argparse
import json
import re
import urllib.parse
import urllib.request

from ingest_common import (CITY, add_city_arg, get_city, has_japanese, in_bbox, name_norm, place_id,
                           print_stats, run_db)

API = "https://en.wikivoyage.org/w/api.php"
WIKI = "https://en.wikivoyage.org/wiki/"
USER_AGENT = "ai-travel-route-ingest/0.1 (open-data import script; python-urllib)"
LICENSE = "CC BY-SA 4.0"
TYPES = ("see", "eat", "drink")

# drink 목록 중 카페로 받는 기준(카페가 아닌 drink = 술집·클럽은 테마가 없어 버린다):
#  1) 소제목이 술집류(bar·pub·club·nightlife·izakaya·sake·beer·wine)면 카페 아님.
#  2) 이름·본문에 술 단어(bar·pub·club·izakaya·beer·cocktail·sake·whisky·wine·brewery)가 있으면 카페 아님
#     ("Cafe de Jumpin'"처럼 이름만 카페인 술집, 낮 카페·밤 바 겸업은 빼는 쪽으로).
#  3) 소제목이 카페류(cafe·coffee·tea·kissa)이거나, 이름·본문에 카페 단어
#     (cafe·café·coffee·kissaten·kissa·tea room·teahouse·喫茶·カフェ·珈琲·コーヒー)가 있으면 카페.
#  4) 그 밖은 카페 아님.
_BAR_WORDS = re.compile(r"\b(bars?|pubs?|clubs?|nightclubs?|nightlife|izakaya|beers?|cocktails?|sake|"
                        r"whiske?y|wines?|brewery|breweries)\b", re.I)
_CAFE_SECTION = re.compile(r"caf[eé]|coffee|\btea\b|kissa", re.I)
_CAFE_WORDS = re.compile(r"caf[eé]|coffee|kissaten|\bkissa\b|tea ?room|teahouse|喫茶|カフェ|珈琲|コーヒー", re.I)


def theme_for(listing: dict) -> str | None:
    kind = listing["type"]
    if kind == "see":
        return "sight"
    if kind == "eat":
        return "food"
    section = listing.get("section") or ""
    text = f"{listing.get('name') or ''} {listing.get('content') or ''}"
    if _BAR_WORDS.search(section) or _BAR_WORDS.search(text):
        return None
    if _CAFE_SECTION.search(section) or _CAFE_WORDS.search(text):
        return "cafe"
    return None


# ---------- wikitext 파싱 ----------

def _matching_close(text: str, start: int) -> int:
    """text[start:]가 '{{'로 시작할 때 짝이 맞는 '}}' 끝 위치. 못 찾으면 -1."""
    depth, i = 0, start
    while i < len(text) - 1:
        pair = text[i:i + 2]
        if pair == "{{":
            depth += 1
            i += 2
        elif pair == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                return i
        else:
            i += 1
    return -1


def _split_params(body: str) -> list[str]:
    """틀 본문을 최상위 '|'로 나눈다({{…}}·[[…]] 안의 '|'는 무시)."""
    parts, depth, cur, i = [], 0, [], 0
    while i < len(body):
        two = body[i:i + 2]
        if two in ("{{", "[["):
            depth += 1
            cur.append(two)
            i += 2
            continue
        if two in ("}}", "]]"):
            depth -= 1
            cur.append(two)
            i += 2
            continue
        if body[i] == "|" and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(body[i])
        i += 1
    parts.append("".join(cur))
    return parts


_LANG_TPL = re.compile(r"\{\{\s*lang\s*\|[^|{}]*\|([^{}]*?)\}\}", re.I)
_ANY_TPL = re.compile(r"\{\{[^{}]*\}\}")
_LINK = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")
_EXT_LINK = re.compile(r"\[https?://\S+\s*([^\]]*)\]")
_HTML = re.compile(r"<[^>]+>")


def clean(text: str) -> str:
    text = _LANG_TPL.sub(r"\1", text)
    while _ANY_TPL.search(text):
        text = _ANY_TPL.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = _EXT_LINK.sub(r"\1", text)
    text = _HTML.sub("", text).replace("'''", "").replace("''", "")
    text = text.replace("&yen;", "¥").replace("&nbsp;", " ").replace("&amp;", "&")
    return " ".join(text.split())


def _float(v: str):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


_HEADING = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$", re.M)
_OPEN = re.compile(r"\{\{\s*(see|eat|drink|do|buy|sleep|go|listing)\s*(?=[|}\n])", re.I)


def parse_listings(wikitext: str) -> list[dict]:
    """see/eat/drink 목록을 순서대로 꺼낸다. section = 가장 가까운 소제목(카페 판정용)."""
    headings = [(m.start(), m.group(2)) for m in _HEADING.finditer(wikitext)]
    out, pos = [], 0
    while (m := _OPEN.search(wikitext, pos)):
        end = _matching_close(wikitext, m.start())
        if end < 0:
            break
        pos = end
        params = {}
        for part in _split_params(wikitext[m.end():end - 2])[1:]:
            key, sep, value = part.partition("=")
            if sep:
                params[key.strip().lower()] = value.strip()
        kind = m.group(1).lower()
        if kind == "listing":
            kind = params.get("type", "").lower()
        if kind not in TYPES:
            continue
        name = clean(params.get("name", ""))
        if not name:
            continue
        section = ""
        for hpos, htitle in headings:
            if hpos > m.start():
                break
            section = htitle
        out.append({
            "type": kind, "name": name, "alt": clean(params.get("alt", "")),
            "lat": _float(params.get("lat")), "lng": _float(params.get("long")),
            "wikidata": params.get("wikidata", "").strip() or None,
            "content": clean(params.get("content", "")), "section": clean(section),
        })
    return out


# ---------- 행 만들기 ----------

def build_rows(pages, city: str = CITY):
    """pages = [(page{title,timestamp}, listings)]. 반환 [{place, text|None}], 통계."""
    bbox = get_city(city).bbox
    rows, seen = [], set()
    stats = {"pages": len(pages), "listings": 0, "no_theme": 0, "out_of_bbox": 0,
             "duplicates": 0, "rows": 0, "with_coords": 0, "with_text": 0}
    for page, listings in pages:
        title = page["title"]
        url = WIKI + title.replace(" ", "_")
        area = title.split("/", 1)[1] if "/" in title else None
        for x in listings:
            stats["listings"] += 1
            theme = theme_for(x)
            if theme is None:
                stats["no_theme"] += 1
                continue
            lat, lng = x["lat"], x["lng"]
            if lat is not None and lng is not None and not in_bbox(lat, lng, bbox):
                stats["out_of_bbox"] += 1  # 당일치기 등 도시 bbox 밖 목록
                continue
            if lat is None or lng is None:
                lat = lng = None
            key = x["wikidata"] or f"{url}#{name_norm(x['name'])}"
            if key in seen:
                stats["duplicates"] += 1  # 여러 문서에 같은 장소 → 먼저 나온 것만
                continue
            seen.add(key)
            pid = place_id("wv", key)
            place = {
                "id": pid, "city": city, "name_en": x["name"],
                "name_ja": x["alt"] if has_japanese(x["alt"]) else None,
                "lat": lat, "lng": lng, "coord_source": "wikivoyage" if lat is not None else None,
                "theme": theme, "area": area, "origin": "wikivoyage", "in_wikivoyage": True,
                # A-4 1차 계산: 본 문서 See에 있으면 잘 알려진 곳. 갤러리 지도 여부는 S2b 매칭 뒤 다시 계산.
                "lesser_known": not (area is None and x["type"] == "see"),
                "wikivoyage_key": key, "wikidata_qid": x["wikidata"],
            }
            text = None
            if x["content"]:
                text = {"source": "wikivoyage", "lang": "en", "body": x["content"], "license": LICENSE,
                        "source_url": url, "modified": page["timestamp"]}
                stats["with_text"] += 1
            stats["with_coords"] += lat is not None
            rows.append({"place": place, "text": text})
    stats["rows"] = len(rows)
    return rows, stats


UPSERT_PLACE_SQL = """
INSERT INTO place (id, city, name_en, name_ja, geom, coord_source, theme, area, origin,
                   in_wikivoyage, lesser_known, wikivoyage_key, wikidata_qid, updated_at)
VALUES (%(id)s, %(city)s, %(name_en)s, %(name_ja)s,
        CASE WHEN %(lat)s::float8 IS NULL THEN NULL
             ELSE ST_SetSRID(ST_MakePoint(%(lng)s::float8, %(lat)s::float8), 4326)::geography END,
        %(coord_source)s, %(theme)s, %(area)s, %(origin)s, %(in_wikivoyage)s, %(lesser_known)s,
        %(wikivoyage_key)s, %(wikidata_qid)s, now())
ON CONFLICT (id) DO UPDATE SET
    name_en = EXCLUDED.name_en,
    name_ja = COALESCE(EXCLUDED.name_ja, place.name_ja),
    area = CASE WHEN place.enrich_basis ? 'area' THEN place.area
                ELSE COALESCE(EXCLUDED.area, place.area) END,  -- enrich_places 값은 덮지 않음
    wikidata_qid = COALESCE(EXCLUDED.wikidata_qid, place.wikidata_qid),
    geom = CASE WHEN place.coord_source IS NULL OR place.coord_source = 'wikivoyage'
                THEN EXCLUDED.geom ELSE place.geom END,
    coord_source = CASE WHEN place.coord_source IS NULL OR place.coord_source = 'wikivoyage'
                        THEN EXCLUDED.coord_source ELSE place.coord_source END,
    updated_at = now()
RETURNING COALESCE(merged_into, id)
"""

UPSERT_TEXT_SQL = """
INSERT INTO place_text (place_id, source, lang, body, license, source_url, modified)
VALUES (%(place_id)s, %(source)s, %(lang)s, %(body)s, %(license)s, %(source_url)s, %(modified)s)
ON CONFLICT (place_id, source, lang) DO UPDATE SET
    body = EXCLUDED.body, license = EXCLUDED.license,
    source_url = EXCLUDED.source_url, modified = EXCLUDED.modified
"""


# ---------- MediaWiki API ----------

REV_BATCH = 20     # prop=revisions 한 번에 보낼 제목 수(titles 상한 50·응답 크기 상한 대비 소배치)
MAX_CONTINUE = 20  # 요청 하나에서 continue를 이어받는 상한(넘으면 무한 루프로 보고 멈춘다)


def _api(params: dict) -> dict:
    """MediaWiki API 요청 한 번. continue는 그대로 돌려주고 이어받기는 _api_all이 한다."""
    query = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2", "maxlag": "5"})
    req = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    if "error" in data:
        raise RuntimeError(f"MediaWiki API 오류: {data['error'].get('code')}")
    return data


def _api_all(params: dict) -> list[dict]:
    """continue가 없을 때까지 이어받은 응답 전부(continue 키를 다음 요청 파라미터에 합친다)."""
    responses, cont = [], {}
    for _ in range(MAX_CONTINUE + 1):
        data = _api({**params, **cont})
        responses.append(data)
        if "continue" not in data:
            return responses
        cont = data["continue"]
    raise RuntimeError(f"MediaWiki continue가 {MAX_CONTINUE}회를 넘었습니다(무한 루프 방지).")


def fetch_pages(city: str = CITY) -> list[dict]:
    """본 문서 + '<본 문서>/' 하위 문서(예: Osaka/·Tokyo/)의 최신 wikitext와 수정 시각."""
    main_page = get_city(city).wikivoyage_main
    subs = _api_all({"action": "query", "list": "allpages", "apprefix": main_page + "/",
                     "apnamespace": "0", "apfilterredir": "nonredirects", "aplimit": "max"})
    titles = list(dict.fromkeys([main_page] + [p["title"] for d in subs for p in d["query"]["allpages"]]))
    got, missing = {}, set()
    for i in range(0, len(titles), REV_BATCH):
        for data in _api_all({"action": "query", "prop": "revisions", "titles": "|".join(titles[i:i + REV_BATCH]),
                              "rvprop": "content|timestamp", "rvslots": "main"}):
            for p in data["query"]["pages"]:
                if p.get("missing"):
                    missing.add(p["title"])
                    continue
                if p.get("revisions"):  # 응답 크기 상한에 걸린 문서는 continue 뒤 응답에서 본문이 온다
                    rev = p["revisions"][0]
                    got[p["title"]] = {"title": p["title"], "timestamp": rev["timestamp"],
                                       "wikitext": rev["slots"]["main"]["content"]}
    if main_page in missing:
        raise RuntimeError(f"위키보이지 본 문서가 없습니다: {main_page}")
    lost = [t for t in titles if t not in got and t not in missing]  # 응답에 아예 없던 제목도 포함
    if lost:  # 일부만 받은 채 적재하지 않는다
        raise RuntimeError(f"MediaWiki 본문을 받지 못한 문서: {', '.join(lost)}")
    return sorted(got.values(), key=lambda p: titles.index(p["title"]))  # 본 문서를 먼저


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="DB 접속 없이 가져온·걸러진 행 수만 출력")
    add_city_arg(ap)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    pages = fetch_pages(args.city)
    rows, stats = build_rows([(p, parse_listings(p["wikitext"])) for p in pages], args.city)
    print_stats("wikivoyage", stats)
    themes = {}
    for r in rows:
        themes[r["place"]["theme"]] = themes.get(r["place"]["theme"], 0) + 1
    print_stats("wikivoyage 테마", themes)
    if args.dry_run:
        return

    def work(conn):
        with conn.cursor() as cur:
            for r in rows:
                pid = cur.execute(UPSERT_PLACE_SQL, r["place"]).fetchone()[0]
                if r["text"]:
                    cur.execute(UPSERT_TEXT_SQL, {**r["text"], "place_id": pid})
            n = cur.execute("SELECT count(*) FROM place WHERE origin = 'wikivoyage' AND city = %s",
                            [args.city]).fetchone()[0]
        print(f"[wikivoyage] DB place(origin=wikivoyage, city={args.city}) = {n}")

    run_db(work)


if __name__ == "__main__":
    main()
