"""블로그 여행 후기 수집·추출·체류 통계 CLI. 실제 수집·실제 Claude 호출은 민규가 직접 돌린다.

  search  : 네이버 API HUB 검색 → data/crawl_out/search_<kind>.jsonl(링크 중복 없이 추가)
  fetch   : 블로그 글 본문·이미지 → data/crawl_raw(30일 임시 원본). 카페 글은 이번 버전에서 본문 안 받음
  extract : 글은 규칙으로. 이미지는 --live-images(유료, --max-images·--max-usd 둘 다 필요)일 때만, 아니면 건너뜀
  stats   : extract.jsonl만 읽어 장소 매칭·체류 통계 → stay_stats.json · unmatched.csv
  purge   : 30일 넘은 원본 삭제(fetch·extract는 시작할 때 자동으로 함)

data/crawl_out/extract.jsonl은 오래 두는 사실 파일(글 키·출처·행의 장소 글/시각만, 본문 없음)이라 지우지 않는다.
경로는 늘 저장소 루트 기준이다(실행 위치와 무관).
"""
import argparse
import csv
import json
import os
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import httpx2

import crawl_naver as cn
import stay_stats as ss
import timetable_extract as te
from ingest_common import BACKEND, env_value

REPO = BACKEND.parent
DEFAULT_OUT = REPO / "data" / "crawl_out"
DEFAULT_QUERIES = ["오사카 여행 일정", "오사카 여행 코스", "오사카 2박3일 일정", "오사카 3박4일 일정", "오사카 자유여행 일정표"]
_MEDIA = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}
_sleep = time.sleep  # 시험에서 바꿔 끼움
WORST_IMAGE_USAGE = {"input_tokens": 6000, "output_tokens": 2000}  # 이미지 1장 최악 가정(비용 상한 검사용)
MAX_FAIL_STREAK = 3


def _client():
    return httpx2.Client(timeout=20, follow_redirects=True)


def _live_client():
    import anthropic

    return anthropic.Anthropic(api_key=env_value("ANTHROPIC_API_KEY"), max_retries=0)


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _purge_first(raw: Path) -> bool:
    try:
        n = cn.purge(raw, date.today())
    except Exception as e:
        print(f"30일 원본 삭제 실패로 중단: {type(e).__name__}: {e}")
        return False
    if n:
        print(f"30일 넘은 원본 폴더 {n}개 삭제")
    return True


def _write_atomic(path: Path, records: list[dict]) -> None:
    """같은 폴더 임시 파일에 쓰고 os.replace(중간에 끊겨도 앞 파일이 깨지지 않음)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    os.replace(tmp, path)


def cmd_search(a, out: Path, raw: Path) -> int:
    try:
        key_id, key = env_value("NAVER_API_KEY_ID"), env_value("NAVER_API_KEY")
    except RuntimeError as e:  # 메시지에는 변수 이름만 있음
        print(f"검색 중단: {e}")
        return 1
    path = out / f"search_{a.kind}.jsonl"
    seen = {x["link"] for x in _read_jsonl(path)}
    added = 0
    with _client() as client, path.open("a", encoding="utf-8") as f:
        for q in a.query or DEFAULT_QUERIES:
            # 오류 메시지·헤더에는 키가 들어 있을 수 있어 상태 코드·종류만 출력한다.
            try:
                items = cn.search(client, a.kind, q, key_id, key, max_results=a.max, sort=a.sort)
            except cn.CrawlStopped as e:
                print(f"검색 멈춤: {e}")
                return 1
            except httpx2.HTTPStatusError as e:
                print(f"검색 실패: HTTP {e.response.status_code}")
                return 1
            except ValueError:
                print("검색 실패: 응답 JSON을 읽지 못함")
                return 1
            except httpx2.HTTPError as e:
                print(f"검색 실패: {type(e).__name__}")
                return 1
            for it in items:
                if it.get("link") and it["link"] not in seen:
                    seen.add(it["link"])
                    f.write(json.dumps({**it, "query": q}, ensure_ascii=False) + "\n")
                    added += 1
            print(f"[{q}] 결과 {len(items)}건")
    print(f"새 링크 {added}건 → {path}")
    return 0


def cmd_fetch(a, out: Path, raw: Path) -> int:
    if not _purge_first(raw):
        return 1
    cafe = len(_read_jsonl(out / "search_cafearticle.jsonl"))
    if cafe:
        print(f"카페 글 {cafe}건은 건너뜀(이번 버전은 카페 본문 수집을 구현하지 않음).")
    known = {x["post"] for x in _read_jsonl(out / "extract.jsonl")}
    counts, streak, parse_streak = Counter(), 0, 0
    with _client() as client:
        fetcher = cn.PoliteFetcher(client, a.interval, sleep=_sleep)
        for it in _read_jsonl(out / "search_blog.jsonl"):
            if counts["saved"] >= a.max_posts:
                break
            key = cn.parse_blog_link(it.get("link", ""))
            if not key:
                counts["bad_link"] += 1
                continue
            if f"{key[0]}_{key[1]}" in known or cn.already_saved(raw, *key):
                counts["already"] += 1
                continue
            try:
                post = cn.fetch_post(fetcher, *key)
                images = []
                for url in post.image_urls if a.images else []:
                    got = cn.fetch_image(fetcher, url, post.url)
                    if got:
                        images.append(got)
                    else:
                        counts["image_skipped"] += 1
                cn.save_post(raw, post, images, date.today())
                counts["saved"] += 1
                counts["images"] += len(images)
                streak = parse_streak = 0
            except cn.PostSkipped as e:  # 너무 큰 글·본문 칸 없음: 저장 안 함
                counts[e.reason] += 1
                parse_streak = parse_streak + 1 if e.reason == "parse_failed" else 0
                if parse_streak >= MAX_FAIL_STREAK:  # 본문 칸 없는 페이지가 이어지면 차단 안내일 수 있음
                    print(f"수집 멈춤: 본문을 찾지 못한 글이 연속 {MAX_FAIL_STREAK}번(차단 안내 페이지일 수 있음)")
                    counts["stopped"] = 1
                    break
            except cn.CrawlStopped as e:
                print(f"수집 멈춤: {e}")
                counts["stopped"] = 1
                break
            except Exception as e:  # 글 하나 실패는 건너뛰되, 연속 3번이면 멈춘다
                print(f"글 실패 {key[0]}/{key[1]}: {type(e).__name__}")
                counts["failed"] += 1
                streak += 1
                if streak >= MAX_FAIL_STREAK:
                    print(f"수집 멈춤: 글 받기가 연속 {MAX_FAIL_STREAK}번 실패(마지막 {type(e).__name__})")
                    counts["stopped"] = 1
                    break
        counts["robots_skipped"] = len(fetcher.skipped)
    print(" · ".join(f"{k}={v}" for k, v in sorted(counts.items()) if v) or "받을 글 없음")
    return 1 if counts["stopped"] else 0


def cmd_extract(a, out: Path, raw: Path) -> int:
    if a.live_images and (a.max_images <= 0 or a.max_usd <= 0):
        print("--live-images에는 --max-images(1 이상)와 --max-usd(0보다 큼)가 둘 다 필요합니다.")
        return 2
    if not _purge_first(raw):
        return 1
    client = _live_client() if a.live_images else None
    model = te.MODELS["haiku"]
    records = _read_jsonl(out / "extract.jsonl")  # 사실 파일: 이미지 기록은 그대로 두고 새 것만 더함
    text_at = {r["post"]: i for i, r in enumerate(records) if r["source"] == "text"}
    done_img = {(r["post"], r.get("file")) for r in records if r["source"] == "image"}
    usage, calls, left, skipped, new = {"input_tokens": 0, "output_tokens": 0}, 0, 0, 0, 0
    images_ok = True
    queue = []
    try:
        for meta_path in sorted((raw / "naver_blog").glob("*/*/post.json")):
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            post = f"{meta['blog_id']}_{meta['log_no']}"
            # 글 규칙은 무료·결정적이라 원본이 남아 있으면 늘 다시 뽑는다(규칙을 고친 뒤 재계산)
            rec = {"post": post, "source": "text", "rows": te.extract_from_text(meta.get("text", ""))}
            if post not in text_at:
                text_at[post] = len(records)
                records.append(rec)
                new += 1
            elif records[text_at[post]] != rec:
                records[text_at[post]] = rec
                new += 1
            queue += [(i, post, meta_path, name) for i, name in enumerate(meta.get("images", []))]
        # 이미지는 글마다 1장씩 번갈아(첫 장 → 둘째 장 …): 상한이 몇 글에 몰리지 않게
        for _, post, meta_path, name in sorted(queue, key=lambda q: q[0]):
            if (post, name) in done_img:
                continue
            if not a.live_images:
                skipped += 1
                continue
            worst = model.cost({k: usage[k] + WORST_IMAGE_USAGE[k] for k in usage})
            if not images_ok or calls >= a.max_images or worst > a.max_usd:
                left += 1
                continue
            data = (meta_path.parent / name).read_bytes()
            if len(data) > te.IMAGE_MAX:
                continue
            calls += 1  # 실패해도 돈이 들었을 수 있어 부르기 전에 센다
            try:
                res = te.extract_from_image(client, data, _MEDIA[name.rsplit(".", 1)[1]], model)
            except Exception as e:
                if isinstance(e, ValueError):
                    # 그 이미지 탓(거절·잘린 JSON): 기록해 다시 부르지 않고 다음 이미지로.
                    # 사용량을 모르니 최악 1장으로 셈(--max-usd가 새지 않게)
                    for k in usage:
                        usage[k] += WORST_IMAGE_USAGE[k]
                    print(f"이미지 판독 실패(이 이미지만 건너뜀): {post}/{name} {type(e).__name__}")
                    records.append({"post": post, "source": "image", "file": name, "error": type(e).__name__})
                    new += 1
                    continue
                # API 오류(400 포함: 크레딧·한도·요청 형식일 수 있음)·연결 오류: 기록하지 않고 이번 실행의 이미지 작업만 멈춘다
                print(f"이미지 판독 실패로 남은 이미지는 건너뜀: {type(e).__name__}")
                images_ok = False
                continue
            for k in usage:
                usage[k] += res["usage"][k]
            records.append({"post": post, "source": "image", "file": name, "is_timetable": res["is_timetable"],
                            "unreadable": res["unreadable"], "rows": res["rows"]})
            new += 1
    finally:  # 여기까지 모은 결과는 어떤 경우에도 남긴다
        _write_atomic(out / "extract.jsonl", records)
    print(f"새·바뀐 기록 {new}줄(전체 {len(records)}줄) → {out / 'extract.jsonl'}")
    if a.live_images:
        print(f"이미지 판독 호출 {calls}회 · 입력 {usage['input_tokens']} · 출력 {usage['output_tokens']} 토큰 · "
              f"추정 ${model.cost(usage):.4f}(상한 ${a.max_usd}) · 남긴 이미지 {left}장")
    else:
        print(f"이미지 {skipped}장 건너뜀(--live-images 없음, 비용 0)")
    return 0


def cmd_stats(a, out: Path, raw: Path) -> int:
    places = ss.load_places_db() if a.db else ss.load_places()
    by_post: dict[str, list] = {}
    unmatched, total, matched = Counter(), 0, 0
    for rec in _read_jsonl(out / "extract.jsonl"):
        if not rec.get("rows"):
            continue
        if rec["source"] == "image" and (not rec.get("is_timetable") or rec.get("unreadable") or len(rec["rows"]) < 3):
            continue  # 시간표가 아니거나 못 읽었거나 3줄 미만(간판·메뉴 오인)인 이미지는 쓰지 않음
        rows = [{**r, "place_id": ss.match_place(r["place_text"], places)} for r in rec["rows"]]
        for r in rows:
            total += 1
            if r["place_id"]:
                matched += 1
            else:
                unmatched[r["place_text"]] += 1
        source = "image" if rec["source"] == "image" else "text"
        by_post.setdefault(rec["post"], []).extend({**s, "source": source} for s in ss.samples_from_rows(rows))
    stats = ss.aggregate(list(by_post.items()), places)
    out.mkdir(parents=True, exist_ok=True)
    (out / "stay_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    with (out / "unmatched.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["place_text", "count"])
        w.writerows(unmatched.most_common())
    pct = 100 * matched / total if total else 0.0
    explicit3 = sum(1 for v in stats.values() if v["explicit"]["n"] >= 3)
    gap3 = sum(1 for v in stats.values() if v["gap"]["n"] >= 3)
    print(f"일정 있는 글 {len(by_post)}개 · 행 {total}개 중 매칭 {pct:.1f}%")
    print(f"명시 체류 표본 3개 이상 장소 {explicit3}곳(판단 기준) · 간격 표본 3개 이상 장소 {gap3}곳(참고)")
    return 0


def cmd_purge(a, out: Path, raw: Path) -> int:
    print(f"30일 넘은 원본 폴더 {cn.purge(raw, date.today())}개 삭제")
    return 0


def _abs(p: Path) -> Path:
    return p if p.is_absolute() else REPO / p


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT, help="결과 폴더(기본 data/crawl_out, 상대 경로는 저장소 루트 기준)")
    p.add_argument("--raw", type=Path, default=cn.DEFAULT_RAW, help="원본 폴더(기본 data/crawl_raw, 상대 경로는 저장소 루트 기준)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("--kind", choices=["blog", "cafearticle"], default="blog")
    s.add_argument("--query", action="append")
    s.add_argument("--max", type=int, default=300)
    s.add_argument("--sort", choices=["sim", "date"], default="sim")
    f = sub.add_parser("fetch")
    f.add_argument("--max-posts", type=int, default=50)
    f.add_argument("--interval", type=float, default=3.0)
    f.add_argument("--images", action=argparse.BooleanOptionalAction, default=True)
    e = sub.add_parser("extract")
    e.add_argument("--live-images", action="store_true")
    e.add_argument("--max-images", type=int, default=0)
    e.add_argument("--max-usd", type=float, default=0.0)
    st = sub.add_parser("stats")
    st.add_argument("--db", action="store_true")
    sub.add_parser("purge")
    a = p.parse_args(argv)
    out, raw = _abs(a.out), _abs(a.raw)
    out.mkdir(parents=True, exist_ok=True)
    cmd = {"search": cmd_search, "fetch": cmd_fetch, "extract": cmd_extract, "stats": cmd_stats, "purge": cmd_purge}
    return cmd[a.cmd](a, out, raw)


if __name__ == "__main__":
    sys.exit(main())
