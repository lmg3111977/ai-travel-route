import { describe, expect, it } from "vitest";
import { INITIAL_VIEW, MAX_ZOOM, fitCamera, lerpCamera, easeOf, mercX, mercY, clampView, coverOf, fitBox, googleZoomOf, isInitialView, zoomToward, panBy, pinchStep, wheelFactor, zoomAt } from "../src/map-zoom";

describe("map-zoom (D-049 정적 지도 확대·이동)", () => {
  it("초기 상태는 배율 1·위치 0", () => {
    expect(INITIAL_VIEW).toEqual({ scale: 1, x: 0, y: 0 });
    expect(isInitialView(INITIAL_VIEW)).toBe(true);
    expect(isInitialView({ scale: 1, x: 5, y: 0 })).toBe(false);
    expect(isInitialView({ scale: 2, x: 0, y: 0 })).toBe(false);
  });

  it("커서 위치의 지점이 확대 뒤에도 같은 화면 자리에 남는다", () => {
    const v = zoomAt({ scale: 1, x: 10, y: 20 }, 2, 110, 220);
    // 확대 전 커서 아래 이미지 좌표 = (100, 200) → 확대 뒤 화면 좌표 = x + scale*u
    expect(v).toEqual({ scale: 2, x: -90, y: -180 });
    expect(v.x + v.scale * 100).toBe(110);
    expect(v.y + v.scale * 200).toBe(220);
  });

  it("배율은 1~4배로 묶이고, 묶인 배율 기준으로 위치를 계산한다", () => {
    expect(zoomAt(INITIAL_VIEW, 0.5, 50, 50)).toEqual(INITIAL_VIEW);
    const big = zoomAt({ scale: 3, x: 0, y: 0 }, 10, 30, 60);
    expect(big.scale).toBe(MAX_ZOOM);
    expect(big.x + big.scale * 10).toBeCloseTo(30);
    expect(big.y + big.scale * 20).toBeCloseTo(60);
  });

  it("최대 배율에서 더 확대해도 위치가 변하지 않는다", () => {
    const v = { scale: 4, x: -12, y: -34 };
    expect(zoomAt(v, 2, 100, 100)).toEqual(v);
  });

  it("드래그는 끌린 만큼 그대로 옮긴다(배율 1에서도, 제한 없음)", () => {
    expect(panBy(INITIAL_VIEW, 30, -40)).toEqual({ scale: 1, x: 30, y: -40 });
    expect(panBy({ scale: 2, x: 5, y: 5 }, -10, 10)).toEqual({ scale: 2, x: -5, y: 15 });
  });

  it("휠: 아래로 굴리면 축소(1 미만), 위로 굴리면 확대(1 초과)", () => {
    expect(wheelFactor(100)).toBeLessThan(1);
    expect(wheelFactor(-100)).toBeGreaterThan(1);
    expect(wheelFactor(0)).toBe(1);
    expect(wheelFactor(100) * wheelFactor(-100)).toBeCloseTo(1);
  });

  it("핀치: 두 손가락 거리 비율로 중심점 기준 확대하고, 중심이 움직인 만큼 옮긴다", () => {
    const before = { a: { x: 100, y: 100 }, b: { x: 200, y: 100 } };
    const after = { a: { x: 60, y: 110 }, b: { x: 260, y: 110 } }; // 거리 100 → 200, 중심 (150,100) → (160,110)
    const v = pinchStep(INITIAL_VIEW, [before.a, before.b], [after.a, after.b]);
    expect(v.scale).toBe(2);
    // 확대 전 중심 아래 이미지 좌표 (150,100)이 새 중심 (160,110)에 온다
    expect(v.x + v.scale * 150).toBeCloseTo(160);
    expect(v.y + v.scale * 100).toBeCloseTo(110);
  });

  it("fitBox: 상자 가운데가 틀 가운데로 오고 여백 안에 들어간다(cover 오프셋 포함)", () => {
    // 틀 1000×640, 이미지 640×640 → cover 배율 1.5625, 이미지 1000×1000, 세로 오프셋 -180
    const v = fitBox({ x0: 300, y0: 300, x1: 380, y1: 340 }, 1000, 640, 640, 640, 40);
    expect(v.scale).toBe(MAX_ZOOM); // (560/125=4.5, 560/62.5=9) → 4로 묶임
    expect(v.x + v.scale * (1.5625 * 340)).toBeCloseTo(500);
    expect(v.y + v.scale * (-180 + 1.5625 * 320)).toBeCloseTo(320);
    const all = fitBox({ x0: 0, y0: 0, x1: 640, y1: 640 }, 640, 640, 640, 640, 40);
    expect(all.scale).toBe(1); // 이미지보다 큰 상자도 1배 아래로 줄이지 않는다
  });

  it("fitBox + padRight(보정 패널이 오른쪽을 가림): 상자 가운데가 가려지지 않은 왼쪽 영역(w − padRight)의 가운데로 온다", () => {
    // 1440 화면의 지도 틀 668×720, 패널 400(=너비 268~668을 덮음), 이미지 640×640 → cover 배율 1.125, 가로 오프셋 -26
    const w = 668, h = 720, pr = 400, box = { x0: 250, y0: 280, x1: 390, y1: 360 };
    const { k, ox, oy } = coverOf(w, h, 640, 640);
    const v = fitBox(box, w, h, 640, 640, 80, pr);
    const cx = v.x + v.scale * (ox + k * 320), cy = v.y + v.scale * (oy + k * 320);
    expect(cx).toBeCloseTo((w - pr) / 2, 3); // 134 — 패널(268~668) 밑이 아니라 왼쪽
    expect(cx).toBeLessThan(w - pr);
    expect(cy).toBeCloseTo(h / 2, 3);
    // 상자 전체가 왼쪽 영역 안
    const x0 = v.x + v.scale * (ox + k * box.x0), x1 = v.x + v.scale * (ox + k * box.x1);
    expect(x0).toBeGreaterThanOrEqual(0);
    expect(x1).toBeLessThanOrEqual(w - pr);
    // padRight 0이면 예전과 같다
    expect(fitBox(box, w, h, 640, 640, 80, 0)).toEqual(fitBox(box, w, h, 640, 640, 80));
  });
  it("fitBox + padRight: 틀보다 큰 padRight·아주 좁은 틀에서도 값이 유한하고 이미지 밖이 보이지 않는다", () => {
    for (const [w, pr] of [[300, 400], [300, 299], [1, 50], [640, 0]] as const) {
      const v = fitBox({ x0: 100, y0: 100, x1: 500, y1: 400 }, w, 500, 640, 640, 80, pr);
      expect(Number.isFinite(v.scale) && Number.isFinite(v.x) && Number.isFinite(v.y)).toBe(true);
      expect(v.scale).toBeGreaterThanOrEqual(1);
      const { k, ox } = coverOf(w, 500, 640, 640);
      expect(v.x + v.scale * ox).toBeLessThanOrEqual(1e-6); // 이미지 왼쪽 끝이 틀 왼쪽을 넘음
      expect(v.x + v.scale * (ox + 640 * k)).toBeGreaterThanOrEqual(Math.max(1, w - pr) - 1e-6);
    }
  });
});

// 틀 안에 이미지 밖이 보이는지: 이미지의 네 변이 틀 네 변을 모두 덮어야 한다
function covers(v: { scale: number; x: number; y: number }, w: number, h: number, iw: number, ih: number) {
  const { k, ox, oy } = coverOf(w, h, iw, ih);
  const eps = 1e-6;
  return v.x + v.scale * ox <= eps && v.x + v.scale * (ox + iw * k) >= w - eps
    && v.y + v.scale * oy <= eps && v.y + v.scale * (oy + ih * k) >= h - eps;
}

describe("cover: 칸 전체를 빈 곳 없이 채움", () => {
  const IW = 640, IH = 407; // 칸 1100×700으로 받은 이미지
  it("coverOf: 칸이 이미지보다 가로로 길면 폭에 맞추고 세로가 넘친다", () => {
    const c = coverOf(1100, 700, IW, IH);
    expect(c.k).toBeCloseTo(Math.max(1100 / 640, 700 / 407));
    expect(c.ox).toBeLessThanOrEqual(0);
    expect(c.oy).toBeLessThanOrEqual(0);
  });
  it("처음 보기(루트 전체)·최소 확대(1배)가 칸 네 변을 모두 덮는다", () => {
    const home = fitBox({ x0: 100, y0: 100, x1: 540, y1: 300 }, 1100, 700, IW, IH, 48);
    expect(home.scale).toBeGreaterThanOrEqual(1);
    expect(covers(home, 1100, 700, IW, IH)).toBe(true);
    expect(covers(clampView(INITIAL_VIEW, 1100, 700, IW, IH), 1100, 700, IW, IH)).toBe(true);
    expect(covers(fitBox({ x0: 0, y0: 0, x1: IW, y1: IH }, 1100, 700, IW, IH, 48), 1100, 700, IW, IH)).toBe(true);
  });
  it("칸이 800×700으로 줄어도(이미지는 그대로) 덮는다", () => {
    const home = fitBox({ x0: 100, y0: 100, x1: 540, y1: 300 }, 800, 700, IW, IH, 48);
    expect(covers(home, 800, 700, IW, IH)).toBe(true);
    expect(covers(clampView(INITIAL_VIEW, 800, 700, IW, IH), 800, 700, IW, IH)).toBe(true);
  });
  it("끌기로 가장자리를 넘겨도(큰 이동·확대 상태) 덮는다", () => {
    for (const v of [{ scale: 1, x: 500, y: -500 }, { scale: 2.5, x: 900, y: 900 }, { scale: 4, x: -9999, y: -9999 }]) {
      expect(covers(clampView(panBy(v, 300, -300), 1100, 700, IW, IH), 1100, 700, IW, IH)).toBe(true);
    }
  });
  it("이미 덮는 보기는 바꾸지 않는다", () => {
    const v = { scale: 2, x: -100, y: -50 };
    expect(clampView(v, 1100, 700, IW, IH)).toEqual(v);
  });
  it("가장자리 핀으로 확대해도 이미지 밖이 안 보인다(zoomToward)", () => {
    const v = zoomToward({ x: 5, y: 5 }, INITIAL_VIEW, 1100, 700, IW, IH, 15);
    expect(covers(v, 1100, 700, IW, IH)).toBe(true);
  });
});

describe("zoomToward (상세 지도 panTo + 줌 16과 같게)", () => {
  it("핀을 틀 가운데에 두고 구글 줌 16에 해당하는 배율로 간다(375×320 모바일, 이미지 640×546, 이미지 줌 15)", () => {
    const v = zoomToward({ x: 320, y: 273 }, INITIAL_VIEW, 375, 320, 640, 546, 15);
    expect(googleZoomOf(v.scale, 375, 320, 640, 546, 15)).toBeCloseTo(16);
    const { k, ox, oy } = coverOf(375, 320, 640, 546);
    expect(v.x + v.scale * (ox + k * 320)).toBeCloseTo(375 / 2);
    expect(v.y + v.scale * (oy + k * 273)).toBeCloseTo(160);
  });
  it("지금 더 크게 확대돼 있으면 줄이지 않고(max(현재, 16)), 4배를 넘지 않는다", () => {
    expect(zoomToward({ x: 320, y: 320 }, { scale: 3.5, x: 0, y: 0 }, 640, 640, 640, 640, 15).scale).toBe(3.5);
    expect(zoomToward({ x: 320, y: 320 }, INITIAL_VIEW, 640, 640, 640, 640, 12).scale).toBe(MAX_ZOOM);
  });
  it("데스크톱 틀(900×700)에서도 줌 16", () => {
    expect(googleZoomOf(zoomToward({ x: 320, y: 320 }, INITIAL_VIEW, 900, 700, 640, 640, 15).scale, 900, 700, 640, 640, 15)).toBeCloseTo(16);
  });
});

describe("fitCamera padRight (보정 패널이 상세 지도 오른쪽을 가림)", () => {
  const pts = [{ lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.52 }];
  it("가려진 폭만큼 줌이 낮아지고, 가운데가 오른쪽(경도 증가)으로 옮겨 구간이 왼쪽 가려지지 않은 영역 가운데에 온다", () => {
    const a = fitCamera(pts, 668, 720, 80)!, b = fitCamera(pts, 668, 720, 80, 22, 400)!;
    expect(b.zoom).toBeLessThanOrEqual(a.zoom);
    expect(b.lng).toBeGreaterThan(a.lng);
    // 구간 가운데(경도)가 화면에서 (w − padRight)/2 에 놓인다: 화면 x = w/2 + (mercX(lng) − mercX(center)) × 256 × 2^zoom
    const mid = (pts[0].lng + pts[1].lng) / 2;
    const x = 668 / 2 + (mercX(mid) - mercX(b.lng)) * 256 * 2 ** b.zoom;
    expect(x).toBeCloseTo((668 - 400) / 2, 3);
  });
  it("padRight 0이면 예전과 같고, 틀보다 크면 값이 유한하다", () => {
    expect(fitCamera(pts, 668, 720, 80, 22, 0)).toEqual(fitCamera(pts, 668, 720, 80));
    const c = fitCamera(pts, 300, 500, 80, 22, 400)!;
    expect(Number.isFinite(c.zoom) && Number.isFinite(c.lat) && Number.isFinite(c.lng)).toBe(true);
  });
});

describe("fitCamera (상세 지도 구간 확대의 목표 시점)", () => {
  it("점들을 틀에 여백 80px로 맞추는 가운데·줌을 구한다", () => {
    const pts = [{ lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.52 }];
    const c = fitCamera(pts, 400, 300, 80)!;
    expect(c.lat).toBeCloseTo(34.685, 2);
    expect(c.lng).toBeCloseTo(135.51, 3);
    const big = fitCamera(pts, 800, 600, 80)!;
    expect(big.zoom).toBeGreaterThan(c.zoom); // 틀이 크면 더 확대
    expect(fitCamera(pts, 400, 300, 0)!.zoom).toBeGreaterThan(c.zoom); // 여백이 작으면 더 확대
  });
  it("한 점뿐이면 지도의 확대 한도(기본 22, 지정하면 그 값)로 묶고, 틀 크기를 모르면 null", () => {
    expect(fitCamera([{ lat: 34.7, lng: 135.5 }], 400, 300, 80)!.zoom).toBe(22);
    expect(fitCamera([{ lat: 34.7, lng: 135.5 }], 400, 300, 80, 20)!.zoom).toBe(20);
    expect(fitCamera([{ lat: 34.7, lng: 135.5 }], 0, 0, 80)).toBeNull();
  });
});

describe("lerpCamera·easeOf (상세 지도 카드 이동)", () => {
  const dist = (c: { lat: number; lng: number; zoom: number }, t: { lat: number; lng: number }) =>
    Math.hypot((mercX(t.lng) - mercX(c.lng)), (mercY(t.lat) - mercY(c.lat))) * 256 * 2 ** c.zoom;
  it("확대하며 가도 목표 점의 화면 거리가 프레임마다 줄기만 한다(13→16, 12→16)", () => {
    const to = { lat: 34.7, lng: 135.52, zoom: 16 };
    for (const z0 of [13, 12]) {
      const from = { lat: 34.66, lng: 135.5, zoom: z0 };
      let prev = Infinity;
      for (let i = 0; i <= 20; i++) { const d = dist(lerpCamera(from, to, i / 20), to); expect(d).toBeLessThan(prev); prev = d; }
      expect(prev).toBeCloseTo(0, 6);
    }
  });
  it("k=0은 출발, k=1은 도착 시점", () => {
    const a = { lat: 34.6, lng: 135.4, zoom: 12 }, b = { lat: 34.7, lng: 135.5, zoom: 16 };
    expect(lerpCamera(a, b, 0)).toMatchObject(a);
    const e = lerpCamera(a, b, 1);
    expect(e.lat).toBeCloseTo(b.lat, 9); expect(e.lng).toBeCloseTo(b.lng, 9); expect(e.zoom).toBeCloseTo(16, 9);
  });
  it("easeOf: linear는 그대로, 모르는 값은 linear, 지원하는 ease-in-out은 가운데 0.5", () => {
    expect(easeOf("linear")(0.3)).toBe(0.3);
    expect(easeOf("steps(4)")(0.3)).toBe(0.3); // 지원 안 하는 값은 linear
    expect(easeOf("ease-in-out")(0.5)).toBeCloseTo(0.5);
    expect(easeOf("ease-in-out")(0.25)).toBeLessThan(0.25);
    expect(easeOf("ease-in")(0.5)).toBeLessThan(0.5);
    expect(easeOf("ease-out")(0.5)).toBeGreaterThan(0.5);
  });
});
