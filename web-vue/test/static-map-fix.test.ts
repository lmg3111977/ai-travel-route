// @vitest-environment happy-dom
// 보정 패널이 지도 오른쪽을 가린 폭(padRight)만큼, 고른 구간이 가려지지 않은 왼쪽에 와야 한다(결과.md 5-1-5).
import { afterEach, expect, it } from "vitest";
import { mount } from "@vue/test-utils";
import { coverOf } from "@ai-travel/core";
import StaticMap from "../src/StaticMap.vue";

const OVERLAY = {
  width: 640, height: 640, zoom: 15,
  pins: [{ id: "a", x: 250, y: 300, n: 1 }, { id: "b", x: 390, y: 340, n: 2 }],
  lines: [{ to: "b", points: [{ x: 250, y: 300 }, { x: 390, y: 340 }], dashed: true, day: null }],
} as never;

function frameSize(w: number, h: number) {
  const d = (name: "clientWidth" | "clientHeight") => ({ configurable: true, get(this: HTMLElement) { return this.dataset.testid === "static-map-frame" ? (name === "clientWidth" ? w : h) : 0; } });
  Object.defineProperty(HTMLElement.prototype, "clientWidth", d("clientWidth"));
  Object.defineProperty(HTMLElement.prototype, "clientHeight", d("clientHeight"));
}
afterEach(() => {
  delete (HTMLElement.prototype as unknown as Record<string, unknown>).clientWidth;
  delete (HTMLElement.prototype as unknown as Record<string, unknown>).clientHeight;
});
const viewOf = (w: ReturnType<typeof mount>) => {
  const m = /translate\((-?[\d.]+)px, (-?[\d.]+)px\) scale\((-?[\d.]+)\)/.exec(w.get(".static-layer").attributes("style") ?? "")!;
  return { x: +m[1], y: +m[2], scale: +m[3] };
};
/** 이미지 좌표 (px, py)가 틀 안 어디에 보이는지(x). */
const screenX = (v: { x: number; scale: number }, W: number, H: number, px: number) => { const { k, ox } = coverOf(W, H, 640, 640); return v.x + v.scale * (ox + k * px); };

it("1440 화면(지도 틀 668×720, 패널이 오른쪽 400px를 가림): 고른 구간 중심이 패널 밑이 아니라 왼쪽에 온다", async () => {
  frameSize(668, 720);
  const w = mount(StaticMap, { props: { src: "x.png", alt: "지도", overlay: OVERLAY, focus: null, padRight: 400 }, attachTo: document.body });
  await w.setProps({ focus: { kind: "leg", to: "b" } });
  const cx = screenX(viewOf(w), 668, 720, 320);
  expect(cx).toBeLessThan(668 - 400); // 패널(268~668) 왼쪽
  expect(cx).toBeCloseTo(134, 0);
  // 패널을 닫으면 틀 가운데로
  await w.setProps({ padRight: 0 });
  expect(screenX(viewOf(w), 668, 720, 320)).toBeCloseTo(334, 0);
  w.unmount();
});

it("좁은 창(틀 폭 300에 padRight 400): 계산이 무너지지 않고 이미지 밖이 보이지 않는다", async () => {
  frameSize(300, 500);
  const w = mount(StaticMap, { props: { src: "x.png", alt: "지도", overlay: OVERLAY, focus: { kind: "leg", to: "b" }, padRight: 400 }, attachTo: document.body });
  await w.setProps({ focus: null });
  await w.setProps({ focus: { kind: "leg", to: "b" } });
  const v = viewOf(w);
  expect(Number.isFinite(v.x) && Number.isFinite(v.y) && v.scale >= 1).toBe(true);
  const { k, ox } = coverOf(300, 500, 640, 640);
  expect(v.x + v.scale * ox).toBeLessThanOrEqual(1e-6);
  expect(v.x + v.scale * (ox + 640 * k)).toBeGreaterThanOrEqual(1 - 1e-6);
  w.unmount();
});
