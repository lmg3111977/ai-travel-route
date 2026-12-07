"""블로그 후기 수집·시간표 추출·체류 통계 시험. 네트워크·실제 Claude 없음(MockTransport·가짜 시계·FakeImageClient).

HTML은 모두 지어낸 장소 이름으로 만든 합성 문서다(실제 수집 HTML을 쓰지 않는다).
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import httpx2
import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "scripts"))

import crawl_naver as cn  # noqa: E402
import crawl_reviews  # noqa: E402
import stay_stats as ss  # noqa: E402
import timetable_extract as te  # noqa: E402


def mock_client(handler):
    return httpx2.Client(transport=httpx2.MockTransport(handler))


# ---------- 검색 ----------

def _items(n, start):
    return [{"title": f"<b>가상</b> 일정 {start + i} &amp; 코스", "link": f"https://blog.naver.com/u{start + i}/{100 + i}",
             "description": "<b>설명</b> &lt;1&gt;", "bloggername": "x", "bloggerlink": "y", "postdate": "20261201"}
            for i in range(n)]


def test_search_headers_params_and_tag_strip():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx2.Response(200, json={"total": 3, "start": 1, "display": 3, "items": _items(3, 1)})

    out = cn.search(mock_client(handler), "blog", "가상 일정", "KID", "KEY", max_results=300)
    assert len(seen) == 1  # total 3이면 한 번에 끝
    req = seen[0]
    assert req.url.path == "/search/v1/blog" and req.url.host == "naverapihub.apigw.ntruss.com"
    assert req.headers["X-NCP-APIGW-API-KEY-ID"] == "KID" and req.headers["X-NCP-APIGW-API-KEY"] == "KEY"
    assert req.url.params["query"] == "가상 일정" and req.url.params["start"] == "1"
    assert req.url.params["display"] == "100" and req.url.params["sort"] == "sim"
    assert out[0]["title"] == "가상 일정 1 & 코스" and out[0]["description"] == "설명 <1>"


def test_search_paginates_and_stops_at_max_and_start_limit():
    starts = []

    def handler(req):
        s, d = int(req.url.params["start"]), int(req.url.params["display"])
        starts.append((s, d))
        return httpx2.Response(200, json={"total": 50000, "start": s, "display": d, "items": _items(d, s)})

    out = cn.search(mock_client(handler), "cafearticle", "q", "a", "b", max_results=150)
    assert starts == [(1, 100), (101, 50)] and len(out) == 150
    starts.clear()
    out = cn.search(mock_client(handler), "blog", "q", "a", "b", max_results=5000)
    assert starts[-1][0] == 901 and len(starts) == 10 and len(out) == 1000  # start는 1000을 넘지 않음


def test_search_429_stops_with_clear_error():
    with pytest.raises(cn.CrawlStopped, match="429"):
        cn.search(mock_client(lambda r: httpx2.Response(429)), "blog", "q", "a", "b")


# ---------- 링크 ----------

@pytest.mark.parametrize("url,expected", [
    ("https://blog.naver.com/fakeuser/223000000001", ("fakeuser", "223000000001")),
    ("https://m.blog.naver.com/fakeuser/223000000001", ("fakeuser", "223000000001")),
    ("https://blog.naver.com/PostView.naver?blogId=fake_u&logNo=42", ("fake_u", "42")),
    ("https://blog.naver.com/PostView.nhn?logNo=42&blogId=fake_u", ("fake_u", "42")),
    ("https://m.blog.naver.com/PostView.naver?blogId=fake_u&logNo=42", ("fake_u", "42")),
    ("https://cafe.naver.com/somecafe/123", None),
    ("https://blog.naver.com/fakeuser", None),
    ("https://example.com/fakeuser/123", None),
    ("https://blog.naver.com/PostView.naver?blogId=../etc&logNo=42", None),  # blogId 형식 검사
    ("https://blog.naver.com/PostView.naver?blogId=fake_u&logNo=4a2", None),  # logNo는 숫자만
    ("https://blog.naver.com/bad.id/123", None),
])
def test_parse_blog_link(url, expected):
    assert cn.parse_blog_link(url) == expected


# ---------- 본문 ----------

SE_ONE = """<html><head><title>가상 제목 : 네이버 블로그</title></head><body>
<div class="se-title-text"><span>가짜섬 2박3일 일정</span></div>
<div class="se-main-container">
  <div class="se-module se-module-text"><p class="se-text-paragraph"><span>10:00   가짜성 천수각</span></p>
  <p class="se-text-paragraph"><span>12:00 가짜 시장</span></p></div>
  <div class="se-module-image"><img src="https://postfiles.pstatic.net/a/b.jpg?type=w80_blur"
       data-lazy-src="https://postfiles.pstatic.net/a/b.jpg?type=w773"></div>
  <img src="https://postfiles.pstatic.net/a/b.jpg?type=w2">
  <img src="https://blogfiles.pstatic.net/c/d.png">
  <img src="https://storep-phinf.pstatic.net/sticker.gif">
</div>
<div class="footer"><p>바깥 글</p></div></body></html>"""

OLD = """<html><head><title>옛 글 : 네이버 블로그</title></head><body>
<div id="postViewArea"><p>오전 9시 가상공원</p><div>점심 <b>가짜식당</b></div>
<img src="https://blogfiles.pstatic.net/x/y.jpg?type=w1"></div></body></html>"""


def test_fetch_post_se_one():
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx2.Response(200, text=SE_ONE, headers={"content-type": "text/html"})

    post = cn.fetch_post(mock_client(handler), "fakeuser", "77")
    assert seen == ["https://blog.naver.com/PostView.naver?blogId=fakeuser&logNo=77"]
    assert post.title == "가짜섬 2박3일 일정"
    assert post.text == "10:00 가짜성 천수각\n12:00 가짜 시장"
    assert post.image_urls == ["https://postfiles.pstatic.net/a/b.jpg?type=w966",
                               "https://blogfiles.pstatic.net/c/d.png?type=w966"]
    assert post.url == "https://blog.naver.com/fakeuser/77"


def test_fetch_post_old_editor():
    post = cn.fetch_post(mock_client(lambda r: httpx2.Response(200, text=OLD)), "u", "1")
    assert post.title == "옛 글"
    assert post.text == "오전 9시 가상공원\n점심 가짜식당"
    assert post.image_urls == ["https://blogfiles.pstatic.net/x/y.jpg?type=w966"]


# ---------- 이미지 ----------

def test_fetch_image_filters_and_referer():
    bodies = {"/big.jpg": (b"x" * 20_000, "image/jpeg"), "/small.png": (b"x" * 100, "image/png"),
              "/huge.webp": (b"x" * 5_000_001, "image/webp"), "/page": (b"x" * 20_000, "text/html")}
    refs = []

    def handler(req):
        refs.append(req.headers.get("referer"))
        body, ct = bodies[req.url.path]
        return httpx2.Response(200, content=body, headers={"content-type": ct})

    c = mock_client(handler)
    got = cn.fetch_image(c, "https://postfiles.pstatic.net/big.jpg", "https://blog.naver.com/u/1")
    assert got == (b"x" * 20_000, "image/jpeg") and refs == ["https://blog.naver.com/u/1"]
    for p in ("/small.png", "/huge.webp", "/page"):
        assert cn.fetch_image(c, "https://postfiles.pstatic.net" + p, "r") is None


# ---------- 예의 있는 수집 ----------

class FakeTime:
    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def clock(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(round(s, 3))
        self.t += s


def page_handler(robots=(404, ""), page=(200, "<html>ok</html>"), log=None):
    def handler(req):
        if log is not None:
            log.append(req)
        if req.url.path == "/robots.txt":
            status, text = robots.get(req.url.host, (404, "")) if isinstance(robots, dict) else robots
            return httpx2.Response(status, text=text)
        return httpx2.Response(page[0], text=page[1], headers={"content-type": "text/html"})
    return handler


def test_polite_waits_per_host_robots_per_host_and_user_agent():
    ft, log = FakeTime(), []
    f = cn.PoliteFetcher(mock_client(page_handler(log=log)), 3.0, sleep=ft.sleep, clock=ft.clock)
    f.get("https://blog.naver.com/PostView.naver?blogId=a&logNo=1")  # robots 먼저 → 3초 쉼 → 본문
    f.get("https://postfiles.pstatic.net/a.jpg")  # 이미지 호스트도 robots 먼저, 다른 호스트라 처음엔 안 쉼
    f.get("https://postfiles.pstatic.net/b.jpg")  # robots는 호스트마다 한 번만
    assert [(r.url.host, r.url.path) for r in log] == [
        ("blog.naver.com", "/robots.txt"), ("blog.naver.com", "/PostView.naver"),
        ("postfiles.pstatic.net", "/robots.txt"), ("postfiles.pstatic.net", "/a.jpg"),
        ("postfiles.pstatic.net", "/b.jpg")]
    assert ft.sleeps == [3.0, 3.0, 3.0]
    assert all(r.headers["user-agent"] == "ai-travel-route-crawler/0.1" for r in log)


def test_polite_robots_disallowed_image_is_skipped_and_recorded():
    log = []
    robots = {"postfiles.pstatic.net": (200, "User-agent: *\nDisallow: /private/\n")}
    f = cn.PoliteFetcher(mock_client(page_handler(robots=robots, log=log)), 2.0, sleep=lambda s: None)
    assert f.get("https://postfiles.pstatic.net/private/a.jpg") is None
    assert f.skipped == ["https://postfiles.pstatic.net/private/a.jpg"] and not f.stopped
    assert f.get("https://postfiles.pstatic.net/open/b.jpg").status_code == 200
    assert [r.url.path for r in log] == ["/robots.txt", "/open/b.jpg"]
    assert cn.fetch_image(f, "https://postfiles.pstatic.net/private/c.jpg", "r") is None


@pytest.mark.parametrize("host", ["blog.naver.com", "blogfiles.pstatic.net"])
def test_polite_robots_5xx_on_any_host_stops(host):
    f = cn.PoliteFetcher(mock_client(page_handler(robots={host: (500, "")})), 2.0, sleep=lambda s: None)
    with pytest.raises(cn.CrawlStopped):
        f.get(f"https://{host}/PostView.naver?blogId=a&logNo=1" if host.startswith("blog.")
              else f"https://{host}/x.jpg")


def test_polite_refuses_short_interval():
    with pytest.raises(ValueError):
        cn.PoliteFetcher(mock_client(page_handler()), 1.5)


@pytest.mark.parametrize("page", [(429, ""), (403, ""), (200, "<p>자동입력 방지 문자를 입력하세요</p>"),
                                  (200, "<div id='captcha'></div>"), (200, "비정상적인 접근이 감지되었습니다")])
def test_polite_stops_and_stays_stopped(page):
    ft, log = FakeTime(), []
    f = cn.PoliteFetcher(mock_client(page_handler(page=page, log=log)), 2.0, sleep=ft.sleep, clock=ft.clock)
    with pytest.raises(cn.CrawlStopped):
        f.get("https://blog.naver.com/PostView.naver?blogId=a&logNo=1")
    n = len(log)
    with pytest.raises(cn.CrawlStopped):
        f.get("https://postfiles.pstatic.net/a.jpg")
    assert len(log) == n  # 멈춘 뒤에는 요청을 보내지 않음


def test_polite_real_post_with_captcha_word_in_script_does_not_stop():
    """정상 글 페이지 스크립트의 'captcha' 글자(댓글용 등)는 차단이 아니다: 본문 칸이 있으면 계속."""
    page = (200, "<script>var captchaKey='';</script><div class='se-main-container'><p>10:00 가짜성</p></div>")
    f = cn.PoliteFetcher(mock_client(page_handler(page=page)), 2.0, sleep=FakeTime().sleep, clock=FakeTime().clock)
    r = f.get("https://blog.naver.com/PostView.naver?blogId=a&logNo=1")
    assert r.status_code == 200 and f.stopped is None


@pytest.mark.parametrize("body", [
    "<script>var c='se-main-container';</script><div id='captcha'></div>",  # 본문 칸 글자가 스크립트에만
    "<script>var t=\"<div class='se-main-container'>\";</script><div id='captcha'></div>",  # 스크립트 속 div 태그
    "<!-- <div class=\"se-main-container\"> --><div id='captcha'></div>",  # 주석 속 div 태그
    "<div class='se-main-container'><p>비정상적인 접근이 감지되었습니다</p></div>",  # 한국어 안내는 늘 멈춤
])
def test_polite_block_pages_still_stop(body):
    f = cn.PoliteFetcher(mock_client(page_handler(page=(200, body))), 2.0,
                         sleep=FakeTime().sleep, clock=FakeTime().clock)
    with pytest.raises(cn.CrawlStopped):
        f.get("https://blog.naver.com/PostView.naver?blogId=a&logNo=1")


def test_polite_captcha_stop_names_the_marker():
    f = cn.PoliteFetcher(mock_client(page_handler(page=(200, "<p>자동입력 방지 문자</p>"))), 2.0,
                         sleep=FakeTime().sleep, clock=FakeTime().clock)
    with pytest.raises(cn.CrawlStopped, match="자동입력 방지"):
        f.get("https://blog.naver.com/PostView.naver?blogId=a&logNo=1")


@pytest.mark.parametrize("robots", [(200, "User-agent: *\nDisallow: /PostView\n"), (503, ""), (403, "")])
def test_polite_robots_disallow_or_error_stops(robots):
    ft = FakeTime()
    f = cn.PoliteFetcher(mock_client(page_handler(robots=robots)), 2.0, sleep=ft.sleep, clock=ft.clock)
    with pytest.raises(cn.CrawlStopped):
        f.get("https://blog.naver.com/PostView.naver?blogId=a&logNo=1")


def test_polite_robots_network_error_stops():
    def handler(req):
        raise httpx2.ConnectError("down")
    f = cn.PoliteFetcher(mock_client(handler), 2.0, sleep=lambda s: None)
    with pytest.raises(cn.CrawlStopped):
        f.get("https://blog.naver.com/PostView.naver?blogId=a&logNo=1")


@pytest.mark.parametrize("robots", [(200, "User-agent: SomeBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"),
                                    (404, ""), (410, "")])
def test_polite_robots_allows_other_agents_rules_404_410(robots):
    ft = FakeTime()
    f = cn.PoliteFetcher(mock_client(page_handler(robots=robots)), 2.0, sleep=ft.sleep, clock=ft.clock)
    assert f.get("https://blog.naver.com/PostView.naver?blogId=a&logNo=1").status_code == 200


# ---------- 원본 저장·삭제 ----------

def test_save_skip_and_purge(tmp_path):
    post = cn.Post("fakeuser", "77", "https://blog.naver.com/fakeuser/77", "t", "본문", ["u1", "u2"])
    d = cn.save_post(tmp_path, post, [(b"jpg", "image/jpeg"), (b"png", "image/png")], date(2026, 12, 7))
    assert d == tmp_path / "naver_blog" / "20261207" / "fakeuser_77"
    meta = json.loads((d / "post.json").read_text(encoding="utf-8"))
    assert meta["images"] == ["img_01.jpg", "img_02.png"] and meta["text"] == "본문" and "fetched_at" in meta
    assert (d / "img_02.png").read_bytes() == b"png"
    assert cn.already_saved(tmp_path, "fakeuser", "77")
    assert cn.save_post(tmp_path, post, [], date(2026, 12, 9)) is None  # 다른 날짜여도 저장 안 함
    (tmp_path / "naver_blog" / "20261106").mkdir()  # 31일 전 → 삭제
    (tmp_path / "naver_blog" / "20261107").mkdir()  # 30일 전 → 남김
    assert cn.purge(tmp_path, date(2026, 12, 7)) == 1
    assert sorted(p.name for p in (tmp_path / "naver_blog").iterdir()) == ["20261107", "20261207"]


# ---------- 시간 읽기 ----------

@pytest.mark.parametrize("text,expected", [
    ("10:00", 600), ("9:30", 570), ("10시", 600), ("10시 30분", 630), ("10시반", 630), ("오전 10시", 600),
    ("오후 2시", 840), ("PM 2:30", 870), ("14:00", 840), ("오후 12시", 720), ("오전 12시", 0),
    ("25:00", None), ("10:75", None), ("오사카", None), ("2시간", None),
    ("2:30 PM", 870), ("2:30 pm", 870), ("11:00 a.m.", 660), ("12:00 AM", 0), ("24:00", None),
])
def test_parse_time(text, expected):
    assert te.parse_time(text) == expected


def test_extract_from_text_drops_prose_times():
    """본문 속 '10시 이후 …', '9시에 …' 같은 문장은 일정 줄이 아니다."""
    prose = "10시 이후 출국편에 맞춘 예시\n11시 전후로 출발\n12시에 도착했다\n13:00, 입장료는 2000엔\n14시쯤 공원"
    assert te.extract_from_text(prose) == []
    mixed = "14:00｜가짜성 산책\n15:00 — 가상 시장\n16시 전후 — 가짜 공원\n17:00 가짜 타워\n18시 이후 자유"
    assert [r["place_text"] for r in te.extract_from_text(mixed)] == ["가짜성 산책", "가상 시장", "가짜 공원", "가짜 타워"]
    approx = "10시경 가짜성\n11:00~12:00까지 가상 시장\n13시 가짜 타워"
    assert [r["place_text"] for r in te.extract_from_text(approx)] == ["가짜성", "가상 시장", "가짜 타워"]


def test_extract_from_text_forms_and_threshold():
    text = "\n".join(["가짜섬 여행 첫날", "1. 10:00 가짜성", "10:00~11:30 가짜성 천수각", "오전 10시 - 가상 시장",
                      "오후 2시", "14:30 | 가짜 타워", "x" * 10])
    rows = te.extract_from_text(text)
    assert [(r["order"], r["start_min"], r["end_min"], r["place_text"]) for r in rows] == [
        (1, 600, None, "가짜성"), (2, 600, 690, "가짜성 천수각"), (3, 600, None, "가상 시장"), (4, 870, None, "가짜 타워")]
    assert te.extract_from_text("10시에 일어나서 가짜성에 갔다.\n12:00 점심") == []  # 시간 줄 3개 미만


@pytest.mark.parametrize("line,expected", [
    ("2:30 PM 가짜성", (870, None, "가짜성")),          # 뒤에 붙은 PM
    ("오후 2시~4시 가짜랜드", (840, 960, "가짜랜드")),    # 끝에 표시가 없으면 앞의 오후를 따름
    ("PM 2:00 - 4:30 가짜랜드", (840, 990, "가짜랜드")),
    ("11:00~1:00 가짜 시장", (660, 780, "가짜 시장")),   # 끝이 더 이르고 12시간 더하면 맞음
    ("오후 2시~오전 1시 가짜 바", (840, 60, "가짜 바")),  # 끝에 자기 표시가 있으면 그대로
    ("22:00~24:00 가짜 바", (1320, 1440, "가짜 바")),     # 24:00은 범위 끝에서만
    ("10~12시 가짜성", (600, 720, "가짜성")),              # 앞 숫자는 끝의 단위를 빌림
    ("오후 2~4시 가짜랜드", (840, 960, "가짜랜드")),
])
def test_extract_from_text_ranges_and_markers(line, expected):
    rows = te.extract_from_text("\n".join([line, "08:00 가짜 역", "09:00 가짜 역2"]))
    assert (rows[0]["start_min"], rows[0]["end_min"], rows[0]["place_text"]) == expected


# ---------- 이미지 시간표 ----------

CANNED = {"is_timetable": True, "unreadable": False, "rows": [
    {"order": 1, "time_text": "10:00~11:30", "place_text": "가짜성", "note_text": None},
    {"order": 2, "time_text": "오후 1시", "place_text": "가짜 시장", "note_text": "점심"},
    {"order": 3, "time_text": "12:00", "place_text": "가짜 타워", "note_text": None},
    {"order": 4, "time_text": None, "place_text": "숙소", "note_text": None}]}


def test_extract_from_image_request_shape_and_parsing():
    client = te.FakeImageClient(CANNED)
    out = te.extract_from_image(client, b"\x89PNG....", "image/png")
    kw = client.calls[0]
    assert kw["model"] == "claude-haiku-5-5" and kw["thinking"] == {"type": "disabled"}
    assert kw["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": te.IMAGE_SCHEMA}}
    img = kw["messages"][0]["content"][0]
    assert img["type"] == "image" and img["source"]["media_type"] == "image/png" and img["source"]["type"] == "base64"
    assert kw["messages"][0]["content"][1]["type"] == "text" and "지어내지" in kw["system"]
    assert out["is_timetable"] and "order_conflict" not in out  # 시각이 되돌아가면 다음 날로 본다(통계 쪽 규칙)
    assert [(r["start_min"], r["end_min"], r["place_text"]) for r in out["rows"]] == [
        (600, 690, "가짜성"), (780, None, "가짜 시장"), (720, None, "가짜 타워"), (None, None, "숙소")]
    assert out["usage"] == {"input_tokens": 1500, "output_tokens": 200}


class RawClient:
    """content를 그대로 돌려주는 가짜(거절·잘린 응답 흉내)."""

    def __init__(self, content):
        self.content, self.messages = content, self

    def create(self, **kw):
        from types import SimpleNamespace
        return SimpleNamespace(content=self.content, usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def test_extract_from_image_refusal_or_truncated_raises():
    from types import SimpleNamespace
    with pytest.raises(ValueError):
        te.extract_from_image(RawClient([]), b"x", "image/png")  # 글 블록 없음(거절)
    with pytest.raises(ValueError):
        te.extract_from_image(RawClient([SimpleNamespace(type="text", text='{"is_timetable": tr')]), b"x", "image/png")


def test_extract_from_image_default_fake_and_size_limit():
    client = te.FakeImageClient()
    out = te.extract_from_image(client, b"x", "image/jpeg")
    assert out["is_timetable"] is False and out["rows"] == []
    assert te.extract_from_image(client, b"x" * 5_000_001, "image/jpeg") is None and len(client.calls) == 1


# ---------- 장소 매칭·통계 ----------

PLACES = [{"id": "p1", "name_ko": "가짜성", "name_ja": "偽城", "name_en": None},
          {"id": "p2", "name_ko": "가짜성 천수각", "name_ja": None, "name_en": None},
          {"id": "p3", "name_ko": "가상 시장", "name_ja": None, "name_en": None},
          {"id": "p4", "name_ko": "가", "name_ja": None, "name_en": None},
          {"id": "p5", "name_ko": "가짜 전망대", "name_ja": None, "name_en": "Fake Tower Observatory"}]


def test_match_place_substring_needs_60_percent_cover():
    assert ss.match_place("가짜성 천수각 구경", PLACES) == "p2"  # 더 긴 이름, 6/8 글자
    assert ss.match_place("가짜성", PLACES) == "p1"
    assert ss.match_place("가상시장", PLACES) == "p3"  # 띄어쓰기 무시
    assert ss.match_place("가상 시장 옆 타코야키 가게", PLACES) is None  # 이름이 글의 60% 미만 → 다른 가게
    assert ss.match_place("偽城公園", PLACES) is None  # 2/4 = 50%
    assert ss.match_place("숙소 체크인", PLACES) is None  # 한 글자 이름("가")은 부분 일치 안 씀


def test_match_place_real_itinerary_lines():
    """실제 블로그 일정 줄 꼴: 활동어(구경·산책·야경…) 빼기, &·괄호로 나누기, 짧게 쓴 이름(역방향 포함)."""
    places = PLACES + [{"id": "p7", "name_ko": "가짜 도구야스지 상점가", "name_ja": None, "name_en": None}]
    assert ss.match_place("가짜성 야경 산책", places) == "p1"
    assert ss.match_place("가짜성 구경 & 놀잇배", places) == "p1"
    assert ss.match_place("가짜 전망대 구경 (도보 10분)", places) == "p5"
    assert ss.match_place("가짜 도구야스지", places) == "p7"  # 이름 = 줄 + 장소 꼬리(상점가)
    assert ss.match_place("가짜성 & 가상 시장", places) is None  # 두 장소면 체류를 나눌 수 없음
    assert ss.match_place("가상 시장 옆 타코야키 가게", places) is None  # 다른 가게는 여전히 안 맞춤
    assert ss.match_place("가짜성 → 호텔", places) is None  # 이동 줄
    assert ss.match_place("숙소 (가짜성 근처) 체크인", places) is None  # 괄호 속은 메모
    shops = places + [{"id": "p8", "name_ko": "가짜 파크스 카페", "name_ja": None, "name_en": None},
                      {"id": "p9", "name_ko": "가짜 대관람차", "name_ja": None, "name_en": None}]
    assert ss.match_place("가짜 파크스 쇼핑", shops) is None  # 쇼핑몰 줄이 그 안 카페로 가지 않음
    assert ss.match_place("가짜 대관람차", shops) == "p9"  # 이름 속 '관람'은 활동어로 지우지 않음


def test_match_place_fuzzy_needs_92_and_margin_8():
    assert ss.match_place("fake tower observatry", PLACES) == "p5"  # 97.7점
    twin = PLACES + [{"id": "p6", "name_ko": None, "name_ja": None, "name_en": "Fake Tower Observatorz"}]
    assert ss.match_place("fake tower observatry", twin) is None  # 97.7 vs 93.0, 차이 8 미만
    assert ss.match_place("fake tower", PLACES) is None  # 92점 미만


def test_samples_gap_explicit_and_range_filter():
    rows = [{"start_min": 600, "end_min": 690, "place_id": "p1"},
            {"start_min": 700, "end_min": None, "place_id": "p3"},
            {"start_min": 705, "end_min": None, "place_id": "p2"},
            {"start_min": 1105, "end_min": None, "place_id": None},
            {"start_min": 1200, "end_min": None, "place_id": "p1"}]
    # p3 간격 5분(10분 미만)·p2 간격 400분(300분 초과)은 버림, 마지막 p1은 다음 줄이 없어 간격 없음
    assert ss.samples_from_rows(rows) == [{"place_id": "p1", "minutes": 90, "kind": "explicit"}]
    rows[2]["start_min"] = 760  # p3 간격 60분(이동 포함·바로 다음 줄까지), p2 간격 345분은 버림
    assert ss.samples_from_rows(rows) == [{"place_id": "p1", "minutes": 90, "kind": "explicit"},
                                          {"place_id": "p3", "minutes": 60, "kind": "gap"}]


def test_samples_day_boundary_and_missing_next_time():
    rows = [{"start_min": 1140, "end_min": None, "place_id": "p1"},  # 다음 줄이 더 이른 시각 → 다음 날, 간격 없음
            {"start_min": 600, "end_min": None, "place_id": "p3"},   # 2일째
            {"start_min": 660, "end_min": None, "place_id": "p2"},
            {"start_min": None, "end_min": None, "place_id": None},  # 다음 줄에 시각 없음 → p2 간격 없음
            {"start_min": 800, "end_min": None, "place_id": "p5"}]
    assert ss.samples_from_rows(rows) == [{"place_id": "p3", "minutes": 60, "kind": "gap"}]
    assert ss.day_numbers([1140, 600, 660, None, 800, 700]) == [1, 2, 2, 2, 2, 3]


def test_aggregate_one_per_post_quartiles_and_sources():
    posts = [("a", [{"place_id": "p1", "minutes": 60, "kind": "gap", "source": "text"},
                    {"place_id": "p1", "minutes": 200, "kind": "gap", "source": "text"},  # 같은 글 두 번째 → 버림
                    {"place_id": "p1", "minutes": 90, "kind": "explicit", "source": "image"}]),
             ("b", [{"place_id": "p1", "minutes": 80, "kind": "gap", "source": "image"}]),
             ("c", [{"place_id": "p3", "minutes": 30, "kind": "gap", "source": "text"}])]
    out = ss.aggregate(posts, PLACES)
    assert list(out) == ["p1", "p3"]
    assert out["p1"] == {"name_ko": "가짜성", "n_posts": 2,
                         "explicit": {"n": 1, "p25": 90, "p50": 90, "p75": 90},
                         "gap": {"n": 2, "p25": 65, "p50": 70, "p75": 75},
                         "by_source": {"text": 1, "image": 2}}
    assert out["p3"]["explicit"] == {"n": 0, "p25": None, "p50": None, "p75": None}


# ---------- CLI ----------

def _dirs(tmp_path):
    return ["--out", str(tmp_path / "out"), "--raw", str(tmp_path / "raw")]


def _write_extract(tmp_path, recs):
    (tmp_path / "out").mkdir(exist_ok=True)
    (tmp_path / "out" / "extract.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in recs), encoding="utf-8")


def _read_extract(tmp_path):
    p = tmp_path / "out" / "extract.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def test_cli_stats_end_to_end(tmp_path, capsys):
    recs = [{"post": f"u{i}_{i}", "source": "text", "rows": [
        {"order": 1, "start_min": 600, "end_min": 690, "place_text": "오사카성 관람"},
        {"order": 2, "start_min": 700, "end_min": None, "place_text": "도톤보리"},
        {"order": 3, "start_min": 800, "end_min": None, "place_text": "가짜 숙소"}]} for i in range(3)]
    recs.append({"post": "z_9", "source": "image", "file": "img_01.jpg", "rows": []})
    bad = [{"order": 1, "start_min": 600, "end_min": 690, "place_text": "오사카성"}]
    recs.append({"post": "z_8", "source": "image", "file": "img_01.jpg", "is_timetable": False, "unreadable": False,
                 "rows": bad})
    recs.append({"post": "z_7", "source": "image", "file": "img_01.jpg", "is_timetable": True, "unreadable": True,
                 "rows": bad})
    _write_extract(tmp_path, recs)
    assert crawl_reviews.main(_dirs(tmp_path) + ["stats"]) == 0
    stats = json.loads((tmp_path / "out" / "stay_stats.json").read_text(encoding="utf-8"))
    assert stats["pl_fx_01"]["explicit"] == {"n": 3, "p25": 90, "p50": 90, "p75": 90}
    assert stats["pl_fx_01"]["n_posts"] == 3 and stats["pl_fx_01"]["by_source"] == {"text": 3, "image": 0}
    assert stats["pl_fx_02"]["gap"]["n"] == 3 and stats["pl_fx_02"]["gap"]["p50"] == 100
    assert "가짜 숙소,3" in (tmp_path / "out" / "unmatched.csv").read_text(encoding="utf-8-sig")
    printed = capsys.readouterr().out
    assert "일정 있는 글 3개" in printed and "매칭 66.7%" in printed
    assert "명시 체류 표본 3개 이상 장소 1곳" in printed and "간격 표본 3개 이상 장소 1곳" in printed


TIMED = "10:00 가짜성\n12:00 가짜 시장\n14:00 가짜 타워"


def _raw_post(tmp_path, blog_id, log_no, n_images, day=date.today()):
    post = cn.Post(blog_id, log_no, f"https://blog.naver.com/{blog_id}/{log_no}", "t", TIMED, [])
    return cn.save_post(tmp_path / "raw", post, [(b"img", "image/png")] * n_images, day)


def test_cli_extract_skips_images_without_live(tmp_path, capsys):
    _raw_post(tmp_path, "u", "1", 2)
    assert crawl_reviews.main(_dirs(tmp_path) + ["extract"]) == 0
    recs = _read_extract(tmp_path)
    assert [(r["post"], r["source"]) for r in recs] == [("u_1", "text")] and len(recs[0]["rows"]) == 3
    assert "본문" not in json.dumps(recs, ensure_ascii=False) and "text" not in recs[0]
    assert "이미지 2장 건너뜀" in capsys.readouterr().out


def test_cli_extract_reextracts_text_but_keeps_image_records(tmp_path):
    _raw_post(tmp_path, "u", "1", 1)
    img = {"post": "u_1", "source": "image", "file": "img_01.png", "is_timetable": False, "unreadable": False,
           "rows": []}
    _write_extract(tmp_path, [{"post": "u_1", "source": "text", "rows": []}, img])
    assert crawl_reviews.main(_dirs(tmp_path) + ["extract"]) == 0
    recs = _read_extract(tmp_path)
    assert len(recs) == 2 and len(recs[0]["rows"]) == 3 and recs[1] == img


@pytest.mark.parametrize("extra", [["--max-images", "5"], ["--max-usd", "1"],
                                   ["--max-images", "0", "--max-usd", "1"], ["--max-images", "5", "--max-usd", "0"]])
def test_cli_extract_live_requires_both_caps(tmp_path, monkeypatch, extra):
    monkeypatch.setattr(crawl_reviews, "_live_client", lambda: pytest.fail("클라이언트를 만들면 안 됨"))
    assert crawl_reviews.main(_dirs(tmp_path) + ["extract", "--live-images"] + extra) == 2


def test_cli_extract_live_never_exceeds_usd_and_caches(tmp_path, monkeypatch, capsys):
    client = te.FakeImageClient(CANNED)  # 1회 = 1500·200 토큰 = $0.00025, 최악 가정 1회 = 6000·2000 = $0.0016
    monkeypatch.setattr(crawl_reviews, "_live_client", lambda: client)
    _raw_post(tmp_path, "u", "1", 3)
    args = _dirs(tmp_path) + ["extract", "--live-images", "--max-images", "10", "--max-usd", "0.002"]
    assert crawl_reviews.main(args) == 0
    # 1회 전 0+0.0016 ≤ 0.002 · 2회 전 0.00025+0.0016 ≤ 0.002 · 3회 전 0.0005+0.0016 > 0.002 → 멈춤
    assert len(client.calls) == 2
    assert te.MODELS["haiku"].cost({"input_tokens": 3000, "output_tokens": 400}) <= 0.002
    out = capsys.readouterr().out
    assert "호출 2회" in out and "입력 3000" in out and "출력 400" in out and "$0.0005" in out
    assert crawl_reviews.main(_dirs(tmp_path) + ["extract", "--live-images", "--max-images", "10",
                                                 "--max-usd", "0.001"]) == 0
    assert len(client.calls) == 2  # 최악 1회($0.0016)도 상한($0.001)을 넘을 수 있으면 부르지 않음
    args = _dirs(tmp_path) + ["extract", "--live-images", "--max-images", "10", "--max-usd", "0.002"]
    recs = _read_extract(tmp_path)
    assert [(r["source"], r.get("file")) for r in recs] == [("text", None), ("image", "img_01.png"),
                                                            ("image", "img_02.png")]
    assert recs[1]["rows"][1]["start_min"] == 780
    assert crawl_reviews.main(args) == 0  # 다시 돌리면 남은 1장만
    assert len(client.calls) == 3 and len(_read_extract(tmp_path)) == 4


def test_cli_extract_facts_survive_raw_purge(tmp_path):
    _raw_post(tmp_path, "u", "1", 0, day=date.today() - timedelta(days=40))  # 원본은 시작할 때 지워짐
    _write_extract(tmp_path, [{"post": "old_1", "source": "text", "rows": [{"order": 1}]}])
    assert crawl_reviews.main(_dirs(tmp_path) + ["extract"]) == 0
    assert [r["post"] for r in _read_extract(tmp_path)] == ["old_1"]
    assert not list((tmp_path / "raw" / "naver_blog").iterdir())


@pytest.mark.parametrize("cmd", ["extract", "fetch"])
def test_cli_purge_failure_aborts(tmp_path, monkeypatch, cmd):
    _raw_post(tmp_path, "u", "1", 0)

    def boom(*a, **k):
        raise OSError("locked")
    monkeypatch.setattr(cn, "purge", boom)
    monkeypatch.setattr(crawl_reviews, "_client", lambda: pytest.fail("수집하면 안 됨"))
    assert crawl_reviews.main(_dirs(tmp_path) + [cmd]) == 1
    assert not (tmp_path / "out" / "extract.jsonl").exists()


def test_cli_fetch_skips_known_posts_and_saves_new(tmp_path, monkeypatch, capsys):
    log = []

    def handler(req):
        log.append((req.url.host, req.url.path, req.url.params.get("blogId")))
        if req.url.path == "/robots.txt":
            return httpx2.Response(404)
        if req.url.host == "blog.naver.com":
            return httpx2.Response(200, text=SE_ONE, headers={"content-type": "text/html"})
        return httpx2.Response(200, content=b"j" * 20_000, headers={"content-type": "image/jpeg"})

    monkeypatch.setattr(crawl_reviews, "_client", lambda: mock_client(handler))
    monkeypatch.setattr(crawl_reviews, "_sleep", lambda s: None)
    _raw_post(tmp_path, "inraw", "2", 0)
    _write_extract(tmp_path, [{"post": "inext_1", "source": "text", "rows": []}])
    links = ["https://blog.naver.com/inext/1", "https://blog.naver.com/inraw/2", "https://blog.naver.com/fresh/3",
             "https://cafe.naver.com/x/1"]
    (tmp_path / "out" / "search_blog.jsonl").write_text(
        "".join(json.dumps({"link": x}) + "\n" for x in links), encoding="utf-8")
    assert crawl_reviews.main(_dirs(tmp_path) + ["fetch"]) == 0
    assert [x[2] for x in log if x[1] == "/PostView.naver"] == ["fresh"]
    saved = json.loads(next((tmp_path / "raw" / "naver_blog").glob("*/fresh_3/post.json")).read_text(encoding="utf-8"))
    assert saved["images"] == ["img_01.jpg", "img_02.jpg"]


class FailingClient(te.FakeImageClient):
    def __init__(self, fail_at, exc):
        super().__init__(CANNED)
        self.fail_at, self.exc = fail_at, exc

    def create(self, **kwargs):
        if len(self.calls) + 1 == self.fail_at:
            self.calls.append(kwargs)
            raise self.exc
        return super().create(**kwargs)


def test_cli_extract_image_error_stops_images_but_keeps_results(tmp_path, monkeypatch, capsys):
    client = FailingClient(2, RuntimeError("secret detail"))
    monkeypatch.setattr(crawl_reviews, "_live_client", lambda: client)
    _raw_post(tmp_path, "u", "1", 3)
    _raw_post(tmp_path, "v", "2", 0)
    args = _dirs(tmp_path) + ["extract", "--live-images", "--max-images", "10", "--max-usd", "1"]
    assert crawl_reviews.main(args) == 0
    assert len(client.calls) == 2  # 실패한 호출도 세고, 그 뒤 이미지는 부르지 않음
    recs = _read_extract(tmp_path)
    assert [(r["post"], r["source"], r.get("file")) for r in recs] == [
        ("u_1", "text", None), ("v_2", "text", None), ("u_1", "image", "img_01.png")]  # 글 추출은 계속
    out = capsys.readouterr().out
    assert "RuntimeError" in out and "secret detail" not in out and "호출 2회" in out


class BadRequest(Exception):
    status_code = 400


def test_cli_extract_image_own_failure_is_recorded_and_not_retried(tmp_path, monkeypatch, capsys):
    """그 이미지 탓 실패(거절·잘린 JSON = ValueError)는 기록해 다시 부르지 않고, 나머지 이미지는 계속.
    사용량은 최악 1장으로 센다."""
    exc = ValueError("거절·잘림")
    client = FailingClient(1, exc)
    monkeypatch.setattr(crawl_reviews, "_live_client", lambda: client)
    _raw_post(tmp_path, "u", "1", 2)
    args = _dirs(tmp_path) + ["extract", "--live-images", "--max-images", "10", "--max-usd", "1"]
    assert crawl_reviews.main(args) == 0
    assert len(client.calls) == 2
    recs = _read_extract(tmp_path)
    assert [(r["source"], r.get("file"), r.get("error")) for r in recs] == [
        ("text", None, None), ("image", "img_01.png", type(exc).__name__), ("image", "img_02.png", None)]
    first = capsys.readouterr().out
    worst = te.MODELS["haiku"].cost(crawl_reviews.WORST_IMAGE_USAGE)
    assert f"${worst + te.MODELS['haiku'].cost({'input_tokens': 1500, 'output_tokens': 200}):.4f}" in first
    assert crawl_reviews.main(args) == 0 and len(client.calls) == 2  # 다시 돌려도 안 부름
    assert crawl_reviews.main(_dirs(tmp_path) + ["stats"]) == 0  # error 기록은 통계에서 빠짐


def test_cli_extract_400_is_not_recorded_and_stops_images(tmp_path, monkeypatch):
    """400은 크레딧·한도·요청 형식일 수 있어 이미지 탓으로 기록하지 않는다 → 멈추고 다음 실행에서 다시 시도."""
    client = FailingClient(1, BadRequest("credit"))
    monkeypatch.setattr(crawl_reviews, "_live_client", lambda: client)
    _raw_post(tmp_path, "u", "1", 2)
    args = _dirs(tmp_path) + ["extract", "--live-images", "--max-images", "10", "--max-usd", "1"]
    assert crawl_reviews.main(args) == 0
    assert len(client.calls) == 1
    assert [r["source"] for r in _read_extract(tmp_path)] == ["text"]


def test_cli_extract_images_round_robin_across_posts(tmp_path, monkeypatch):
    """상한이 작아도 여러 글의 이미지를 고루 읽는다(앞 글 이미지만 읽지 않게)."""
    client = te.FakeImageClient(CANNED)
    monkeypatch.setattr(crawl_reviews, "_live_client", lambda: client)
    _raw_post(tmp_path, "u", "1", 3)
    _raw_post(tmp_path, "v", "2", 3)
    assert crawl_reviews.main(_dirs(tmp_path) + ["extract", "--live-images", "--max-images", "2",
                                                 "--max-usd", "1"]) == 0
    assert sorted((r["post"], r["file"]) for r in _read_extract(tmp_path) if r["source"] == "image") == [
        ("u_1", "img_01.png"), ("v_2", "img_01.png")]


def test_cli_stats_ignores_image_with_fewer_than_3_rows(tmp_path):
    (tmp_path / "out").mkdir(parents=True, exist_ok=True)
    rec = {"post": "a_1", "source": "image", "file": "img_01.png", "is_timetable": True, "unreadable": False,
           "rows": [{"order": 1, "start_min": 600, "end_min": 690, "place_text": "오사카성"}]}  # fixture에 있는 이름
    (tmp_path / "out" / "extract.jsonl").write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
    assert crawl_reviews.main(_dirs(tmp_path) + ["stats"]) == 0
    assert json.loads((tmp_path / "out" / "stay_stats.json").read_text(encoding="utf-8")) == {}


def test_cli_extract_writes_results_even_on_interrupt(tmp_path, monkeypatch):
    monkeypatch.setattr(crawl_reviews, "_live_client", lambda: FailingClient(1, KeyboardInterrupt()))
    _raw_post(tmp_path, "u", "1", 1)
    with pytest.raises(KeyboardInterrupt):
        crawl_reviews.main(_dirs(tmp_path) + ["extract", "--live-images", "--max-images", "5", "--max-usd", "1"])
    assert [r["source"] for r in _read_extract(tmp_path)] == ["text"]
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["extract.jsonl"]  # 임시 파일이 남지 않음


def test_fetch_post_skips_too_big_and_unparseable():
    big = "<div class='se-main-container'>" + "x" * 2_000_001 + "</div>"
    with pytest.raises(cn.PostSkipped, match="html_too_big"):
        cn.fetch_post(mock_client(lambda r: httpx2.Response(200, text=big)), "u", "1")
    with pytest.raises(cn.PostSkipped, match="parse_failed"):
        cn.fetch_post(mock_client(lambda r: httpx2.Response(200, text="<html><p>없음</p></html>")), "u", "1")


def _fetch_setup(tmp_path, monkeypatch, page, n_links):
    log = []

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx2.Response(404)
        log.append(req.url.params.get("blogId"))
        return httpx2.Response(page[0], text=page[1], headers={"content-type": "text/html"})

    monkeypatch.setattr(crawl_reviews, "_client", lambda: mock_client(handler))
    monkeypatch.setattr(crawl_reviews, "_sleep", lambda s: None)
    (tmp_path / "out").mkdir(exist_ok=True)
    (tmp_path / "out" / "search_blog.jsonl").write_text(
        "".join(json.dumps({"link": f"https://blog.naver.com/u{i}/{i}"}) + "\n" for i in range(n_links)),
        encoding="utf-8")
    return log


def test_cli_fetch_parse_failed_not_saved(tmp_path, monkeypatch, capsys):
    _fetch_setup(tmp_path, monkeypatch, (200, "<html><p>없음</p></html>"), 1)
    assert crawl_reviews.main(_dirs(tmp_path) + ["fetch", "--no-images"]) == 0
    assert "parse_failed=1" in capsys.readouterr().out
    assert not list(tmp_path.rglob("post.json"))


def test_cli_fetch_stops_after_3_consecutive_parse_failures(tmp_path, monkeypatch, capsys):
    """본문 칸 없는 페이지가 연속 3번이면 차단 안내일 수 있어 멈춘다."""
    log = _fetch_setup(tmp_path, monkeypatch, (200, "<html><p>없음</p></html>"), 5)
    assert crawl_reviews.main(_dirs(tmp_path) + ["fetch", "--no-images"]) == 1
    assert log == ["u0", "u1", "u2"]


def test_cli_fetch_stops_after_3_consecutive_failures(tmp_path, monkeypatch, capsys):
    log = _fetch_setup(tmp_path, monkeypatch, (500, "err"), 5)
    assert crawl_reviews.main(_dirs(tmp_path) + ["fetch"]) == 1
    assert log == ["u0", "u1", "u2"]
    assert "연속 3번" in capsys.readouterr().out


@pytest.mark.parametrize("resp,needle", [((500, "oops"), "500"), ((200, "not json"), "JSON")])
def test_cli_search_http_or_json_error(tmp_path, monkeypatch, capsys, resp, needle):
    monkeypatch.setattr(crawl_reviews, "env_value", lambda name: "SECRETVALUE")
    monkeypatch.setattr(crawl_reviews, "_client",
                        lambda: mock_client(lambda r: httpx2.Response(resp[0], text=resp[1])))
    assert crawl_reviews.main(_dirs(tmp_path) + ["search", "--query", "q"]) == 1
    out = capsys.readouterr().out
    assert needle in out and "SECRETVALUE" not in out and "X-NCP" not in out


def test_cli_search_missing_key(tmp_path, monkeypatch, capsys):
    def missing(name):
        raise RuntimeError(f"{name}이(가) 비어 있습니다(환경변수 또는 backend/.env).")
    monkeypatch.setattr(crawl_reviews, "env_value", missing)
    monkeypatch.setattr(crawl_reviews, "_client", lambda: pytest.fail("키 없이 요청하면 안 됨"))
    assert crawl_reviews.main(_dirs(tmp_path) + ["search", "--query", "q"]) == 1
    assert "NAVER_API_KEY_ID" in capsys.readouterr().out
