import { describe, expect, it } from "vitest";
import { INITIAL_VIEW, MAX_ZOOM, fitBox, googleZoomOf, isInitialView, zoomToward, panBy, pinchStep, wheelFactor, zoomAt } from "../src/map-zoom";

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

  it("fitBox: 상자 가운데가 틀 가운데로 오고 여백 안에 들어간다(contain 여백 포함)", () => {
    // 틀 1000×640, 이미지 640 → 한 변 640, 가로 여백 180
    const v = fitBox({ x0: 300, y0: 300, x1: 380, y1: 340 }, 1000, 640, 640, 40);
    expect(v.scale).toBe(MAX_ZOOM); // (560/80=7, 560/40=14) → 4로 묶임
    expect(v.x + v.scale * (180 + 340)).toBeCloseTo(500);
    expect(v.y + v.scale * 320).toBeCloseTo(320);
    const all = fitBox({ x0: 0, y0: 0, x1: 640, y1: 640 }, 640, 640, 640, 40);
    expect(all.scale).toBe(1); // 이미지보다 큰 상자도 1배 아래로 줄이지 않는다
  });
});

describe("zoomToward (상세 지도 panTo + 줌 16과 같게)", () => {
  it("핀을 틀 가운데에 두고 구글 줌 16에 해당하는 배율로 간다(375×320 모바일, 이미지 줌 15)", () => {
    const v = zoomToward({ x: 100, y: 200 }, INITIAL_VIEW, 375, 320, 640, 15);
    expect(googleZoomOf(v.scale, 375, 320, 640, 15)).toBeCloseTo(16);
    const k = 320 / 640;
    expect(v.x + v.scale * ((375 - 320) / 2 + k * 100)).toBeCloseTo(375 / 2);
    expect(v.y + v.scale * (k * 200)).toBeCloseTo(160);
  });
  it("지금 더 크게 확대돼 있으면 줄이지 않고(max(현재, 16)), 4배를 넘지 않는다", () => {
    expect(zoomToward({ x: 0, y: 0 }, { scale: 3.5, x: 0, y: 0 }, 640, 640, 640, 15).scale).toBe(3.5);
    expect(zoomToward({ x: 0, y: 0 }, INITIAL_VIEW, 640, 640, 640, 12).scale).toBe(MAX_ZOOM);
  });
  it("데스크톱 틀(900×700)에서도 줌 16", () => {
    expect(googleZoomOf(zoomToward({ x: 320, y: 320 }, INITIAL_VIEW, 900, 700, 640, 15).scale, 900, 700, 640, 15)).toBeCloseTo(16);
  });
});
