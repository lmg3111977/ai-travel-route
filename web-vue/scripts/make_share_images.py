"""L6 공유 카드·아이콘 PNG 생성(디자인 토큰 색, Noto Sans KR OFL). 사용: python -X utf8 web-vue/scripts/make_share_images.py web-vue/public"""
import sys
from PIL import Image, ImageDraw, ImageFont

out = sys.argv[1]
FONT = "C:/Windows/Fonts/NotoSansKR-VF.ttf"
ROUTE, INK, MUTED, LINE, WHITE = "#1d5fbf", "#18212b", "#5a6573", "#d5dce3", "#ffffff"
SIGHT, FOOD, CAFE = "#1e5b31", "#8a2e14", "#5e3d1c"
S = 2  # 2배로 그린 뒤 줄여 계단 현상 줄임


def font(size, weight):
    f = ImageFont.truetype(FONT, size * S)
    f.set_variation_by_axes([weight])
    return f


def icon(px, path, radius=14):
    im = Image.new("RGBA", (64 * 8, 64 * 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = 8
    d.rounded_rectangle([0, 0, 64 * k - 1, 64 * k - 1], radius=radius * k, fill=ROUTE)
    pts = [(16, 46), (28, 22), (40, 38), (50, 16)]
    pts = [(x * k, y * k) for x, y in pts]
    d.line(pts, fill=WHITE, width=5 * k, joint="curve")
    for x, y in pts:
        d.ellipse([x - 6 * k, y - 6 * k, x + 6 * k, y + 6 * k], fill=WHITE)
    im.resize((px, px), Image.LANCZOS).save(path)


def og(path):
    W, H = 1200, 630
    im = Image.new("RGB", (W * S, H * S), WHITE)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W * S, 12 * S], fill=ROUTE)
    d.text((80 * S, 190 * S), "AI 여행 루트", font=font(84, 700), fill=INK)
    d.text((80 * S, 310 * S), "오사카 하루 동선을", font=font(40, 500), fill=MUTED)
    d.text((80 * S, 366 * S), "순서대로 짜 드려요", font=font(40, 500), fill=MUTED)
    # 오른쪽: 경로선 + 방문 순서 핀(테마 스티커 색)
    stops = [(760, 470, SIGHT), (880, 250, FOOD), (1000, 400, CAFE), (1100, 190, SIGHT)]
    pts = [(x * S, y * S) for x, y, _ in stops]
    d.line(pts, fill=ROUTE, width=14 * S, joint="curve")
    num = font(34, 700)
    for i, (x, y, c) in enumerate(stops, 1):
        r = 38 * S
        d.ellipse([x * S - r, y * S - r, x * S + r, y * S + r], fill=c, outline=WHITE, width=6 * S)
        d.text((x * S, y * S), str(i), font=num, fill=WHITE, anchor="mm")
    d.line([(80 * S, 540 * S), (W * S - 80 * S, 540 * S)], fill=LINE, width=2 * S)
    d.text((80 * S, 570 * S), "ai-travel-route.cacarun37.workers.dev", font=font(26, 400), fill=MUTED, anchor="lm")
    im.resize((W, H), Image.LANCZOS).save(path, optimize=True)


icon(180, f"{out}/apple-touch-icon.png", radius=0)  # iOS가 모서리를 직접 둥글게 함
icon(32, f"{out}/favicon-32.png")
og(f"{out}/og-image.png")
