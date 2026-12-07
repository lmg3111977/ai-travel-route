"""네이버 블로그 여행 후기 수집: API HUB 검색 · 글 본문/이미지 받기 · 예의 있는 수집 · 원본 임시 저장(30일).

실제 수집은 민규가 직접 돌린다. 시험은 httpx2.MockTransport로만 한다(네트워크 없음).
"""
import html
import json
import re
import shutil
import time
import urllib.robotparser
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit, urlunsplit

from ingest_common import BACKEND

SEARCH_URL = "https://naverapihub.apigw.ntruss.com/search/v1/{kind}"
USER_AGENT = "ai-travel-route-crawler/0.1"  # 브라우저인 척하지 않는다
IMAGE_HOSTS = {"postfiles.pstatic.net", "blogfiles.pstatic.net"}
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
IMAGE_MIN, IMAGE_MAX = 15_000, 5_000_000  # 이보다 작으면 스티커·아이콘, 크면 안 받음
CAPTCHA_MARKERS = ("captcha", "자동입력 방지", "비정상적인 접근")
DEFAULT_RAW = BACKEND.parent / "data" / "crawl_raw"
HTML_MAX = 2_000_000  # 이보다 큰 글 페이지는 건너뜀
_TAG = re.compile(r"<[^>]+>")
_BLOG_ID = re.compile(r"[A-Za-z0-9_-]+")


class CrawlStopped(RuntimeError):
    """차단·속도 제한·robots 거부. 이후 요청은 모두 거절한다."""


class PostSkipped(Exception):
    """글 하나를 저장하지 않고 건너뜀(reason: html_too_big | parse_failed). 실패로 세지 않는다."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _clean(text: str) -> str:
    return html.unescape(_TAG.sub("", text or "")).strip()


# ---------- 검색 ----------

def search(client, kind: str, query: str, key_id: str, key: str, max_results: int = 100,
           sort: str = "sim") -> list[dict]:
    """API HUB 검색(blog|cafearticle). start는 1~1000, display는 1~100."""
    assert kind in ("blog", "cafearticle") and sort in ("sim", "date")
    headers = {"X-NCP-APIGW-API-KEY-ID": key_id, "X-NCP-APIGW-API-KEY": key}
    out, start = [], 1
    while len(out) < max_results and start <= 1000:
        display = min(100, max_results - len(out))
        r = client.get(SEARCH_URL.format(kind=kind), headers=headers,
                       params={"query": query, "display": display, "start": start, "sort": sort})
        if r.status_code == 429:
            raise CrawlStopped("검색 API 429(호출 한도 초과): 잠시 뒤 다시 실행하세요.")
        r.raise_for_status()
        data = r.json()
        items = data.get("items") or []
        for it in items:
            it = dict(it)
            it["title"], it["description"] = _clean(it.get("title")), _clean(it.get("description"))
            out.append(it)
        start += display
        if not items or start > int(data.get("total") or 0):
            break
    return out


# ---------- 링크 ----------

def parse_blog_link(url: str):
    """블로그 글 주소 → (blogId, logNo). blogId는 영문·숫자·_·-, logNo는 숫자만. 그 밖은 None."""
    u = urlsplit(url)
    if u.hostname not in ("blog.naver.com", "m.blog.naver.com"):
        return None
    parts = [p for p in u.path.split("/") if p]
    if len(parts) == 1 and parts[0] in ("PostView.naver", "PostView.nhn"):
        q = parse_qs(u.query)
        key = (q.get("blogId") or [""])[0], (q.get("logNo") or [""])[0]
    elif len(parts) == 2:
        key = parts[0], parts[1]
    else:
        return None
    if _BLOG_ID.fullmatch(key[0]) and key[1].isascii() and key[1].isdigit():
        return key
    return None


# ---------- 본문 ----------

@dataclass
class Post:
    blog_id: str
    log_no: str
    url: str
    title: str
    text: str
    image_urls: list


def _norm_image(url: str) -> str | None:
    u = urlsplit(url)
    if u.hostname not in IMAGE_HOSTS:
        return None
    q = [(k, v) for k, v in parse_qsl(u.query) if k != "type"] + [("type", "w966")]
    return urlunsplit((u.scheme or "https", u.netloc, u.path, urlencode(q), ""))


_BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "blockquote"}


class _PostParser(HTMLParser):
    """본문 컨테이너(div.se-main-container 또는 div#postViewArea) 안 글·이미지, 제목을 모은다."""

    def __init__(self, container: str):
        super().__init__(convert_charrefs=True)
        self.container = container  # "se" | "old"
        self.depth = 0  # 컨테이너 안 div 깊이(0 = 밖)
        self.found = False
        self.buf, self.images = [], []
        self.title_tag, self.title_depth, self.title_buf = None, 0, []
        self.in_head_title, self.head_title = False, []

    def _is_container(self, tag, a):
        if tag != "div":
            return False
        if self.container == "se":
            return "se-main-container" in (a.get("class") or "").split()
        return a.get("id") == "postViewArea"

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_head_title = True
        if self.title_tag:
            self.title_depth += tag == self.title_tag
        elif "se-title-text" in (a.get("class") or "").split():
            self.title_tag, self.title_depth = tag, 1
        if self.depth == 0:
            if not self.found and self._is_container(tag, a):
                self.found, self.depth = True, 1
            return
        if tag == "div":
            self.depth += 1
        if tag in _BLOCK:
            self.buf.append("\n")
        if tag == "img":
            src = _norm_image(a.get("data-lazy-src") or a.get("src") or "")
            if src and src not in self.images:
                self.images.append(src)

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_head_title = False
        if self.title_tag and tag == self.title_tag:
            self.title_depth -= 1
            if self.title_depth == 0:
                self.title_tag = "done"
        if self.depth:
            if tag in _BLOCK:
                self.buf.append("\n")
            if tag == "div":
                self.depth -= 1

    def handle_data(self, data):
        if self.in_head_title:
            self.head_title.append(data)
        if self.title_tag and self.title_tag != "done":
            self.title_buf.append(data)
        if self.depth:
            self.buf.append(data)

    def result(self):
        lines = (" ".join(line.split()) for line in "".join(self.buf).split("\n"))
        title = " ".join("".join(self.title_buf).split())
        if not title:
            title = " ".join("".join(self.head_title).split()).removesuffix(": 네이버 블로그").strip()
        return title, "\n".join(x for x in lines if x), self.images


def has_post_container(page: str) -> bool:
    """본문 파서와 같은 기준으로 실제 본문 칸이 있는지(스크립트·주석 속 글자는 태그로 안 읽힘)."""
    for kind in ("se", "old"):
        p = _PostParser(kind)
        p.feed(page)
        if p.found:
            return True
    return False


def parse_post_html(page: str, blog_id: str, log_no: str) -> Post:
    for kind in ("se", "old"):
        p = _PostParser(kind)
        p.feed(page)
        if p.found:
            break
    else:
        raise PostSkipped("parse_failed")  # 본문 칸을 못 찾음(형식이 다른 글)
    title, text, images = p.result()
    return Post(blog_id, log_no, f"https://blog.naver.com/{blog_id}/{log_no}", title, text, images)


def fetch_post(client, blog_id: str, log_no: str) -> Post:
    r = client.get(f"https://blog.naver.com/PostView.naver?blogId={blog_id}&logNo={log_no}")
    r.raise_for_status()
    if len(r.content) > HTML_MAX:
        raise PostSkipped("html_too_big")
    return parse_post_html(r.text, blog_id, log_no)


def fetch_image(client, url: str, referer: str):
    """이미지 받기(Referer 필요). 형식·크기 조건에 안 맞거나 robots가 막으면 None."""
    r = client.get(url, headers={"Referer": referer})
    if r is None:  # robots가 막아 건너뜀
        return None
    media = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    if r.status_code != 200 or media not in IMAGE_TYPES or not IMAGE_MIN <= len(r.content) <= IMAGE_MAX:
        return None
    return r.content, media


# ---------- 예의 있는 수집 ----------

class PoliteFetcher:
    """차례대로, 같은 호스트는 min_interval_s 간격. 403/429·캡차가 보이면 멈추고 이후 모두 거절."""

    def __init__(self, client, min_interval_s: float = 3.0, sleep=time.sleep, clock=time.monotonic):
        if min_interval_s < 2.0:
            raise ValueError("min_interval_s는 2초 이상이어야 합니다.")
        self.client, self.interval, self.sleep, self.clock = client, min_interval_s, sleep, clock
        self.last: dict[str, float] = {}
        self.stopped: str | None = None
        self.robots: dict[str, urllib.robotparser.RobotFileParser] = {}  # 호스트마다 한 번
        self.skipped: list[str] = []  # robots가 막아 건너뛴 주소

    def _stop(self, why: str):
        self.stopped = why
        raise CrawlStopped(why)

    def _raw_get(self, url: str, headers=None):
        host = urlsplit(url).hostname
        if host in self.last:
            wait = self.interval - (self.clock() - self.last[host])
            if wait > 0:
                self.sleep(wait)
        try:
            return self.client.get(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
        finally:
            self.last[host] = self.clock()

    def _allowed(self, url: str) -> bool:
        """그 호스트의 robots.txt(우리 UA 기준). 200은 규칙대로, 404/410은 허용, 그 밖(5xx·네트워크 오류 등)은 멈춤."""
        u = urlsplit(url)
        if u.hostname not in self.robots:
            try:
                r = self._raw_get(f"{u.scheme or 'https'}://{u.netloc}/robots.txt")
            except Exception as e:  # 네트워크 오류 → 닫힌 쪽으로(수집 안 함)
                self._stop(f"{u.hostname} robots.txt를 받지 못해 멈춤: {type(e).__name__}")
            if r.status_code not in (200, 404, 410):
                self._stop(f"{u.hostname} robots.txt 응답 {r.status_code}: 멈춤")
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            self.robots[u.hostname] = rp
        return self.robots[u.hostname].can_fetch(USER_AGENT, url)

    def get(self, url: str, headers=None):
        """응답, 또는 robots가 막은 주소면 None(skipped에 기록). 글 페이지(PostView)가 막히면 멈춤."""
        if self.stopped:
            raise CrawlStopped(f"이미 멈춤: {self.stopped}")
        if not self._allowed(url):
            if urlsplit(url).path.startswith("/PostView"):
                self._stop(f"robots.txt가 글 페이지를 막음: {urlsplit(url).path}")
            self.skipped.append(url)
            return None
        r = self._raw_get(url, headers)
        if r.status_code in (403, 429):
            self._stop(f"HTTP {r.status_code}: 차단·속도 제한으로 멈춤")
        if "text" in (r.headers.get("content-type") or ""):  # 이미지 본문은 검사하지 않음
            low = r.text.lower()
            hit = next((m for m in CAPTCHA_MARKERS if m in low), None)
            # 영어 'captcha'만, 실제 본문 칸이 있는 정상 글이면 넘어간다(스크립트 속 댓글용 글자 등).
            # 한국어 안내 문구는 본문 칸이 있어도 늘 멈춘다.
            if hit and not (hit == "captcha" and has_post_container(r.text)):
                self._stop(f"캡차·비정상 접근 안내('{hit}')가 보여 멈춤")
        return r


# ---------- 원본 저장 ----------

_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}


def already_saved(root: Path, blog_id: str, log_no: str) -> bool:
    return any((Path(root) / "naver_blog").glob(f"*/{blog_id}_{log_no}/post.json"))


def save_post(root: Path, post: Post, images, today: date):
    """<root>/naver_blog/<YYYYMMDD>/<blogId>_<logNo>/에 post.json·img_NN.<ext>. 이미 있으면 None."""
    if already_saved(root, post.blog_id, post.log_no):
        return None
    d = Path(root) / "naver_blog" / today.strftime("%Y%m%d") / f"{post.blog_id}_{post.log_no}"
    d.mkdir(parents=True, exist_ok=True)
    names = []
    for i, (data, media) in enumerate(images, 1):
        names.append(f"img_{i:02d}.{_EXT[media]}")
        (d / names[-1]).write_bytes(data)
    meta = {k: v for k, v in asdict(post).items() if k != "image_urls"}
    meta.update(images=names, fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    (d / "post.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def purge(root: Path, today: date, days: int = 30) -> int:
    """days일보다 오래된 날짜 폴더를 지운다. 지운 수를 돌려준다."""
    base, n = Path(root) / "naver_blog", 0
    for d in base.iterdir() if base.exists() else []:
        try:
            day = datetime.strptime(d.name, "%Y%m%d").date()
        except ValueError:
            continue
        if (today - day).days > days:
            shutil.rmtree(d)
            n += 1
    return n
