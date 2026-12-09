import { describe, expect, it } from "vitest";
import { STATIC_SIZE, focusBox, staticImageSize, sameFocus, staticMapUrl, staticOverlay } from "../src/static-map";
import { initialRouteState, type RouteState } from "../src/route-state";
import { applyReplace } from "../src/replace";
import type { Leg, Place } from "../src/contract";

const START = { lat: 34.6662, lng: 135.5013 };
const place = (id: string, i: number): Place => ({
  type: "place", id, name_ko: id, name_local: id, theme: "sight", lat: 34.6 + i / 100, lng: 135.5 + i / 100,
  badges: [], price_band: null, closed_unknown: false, google_place_id: null,
});
const leg = (from: string, to: string, mode: Leg["mode"] = "walk"): Leg => ({
  from, to, mode, minutes: 10, meters: 800, polyline: null, estimated: mode === "transit_est", maps_url: null,
});
function done(ids: string[], modes: Leg["mode"][] = []): RouteState {
  const places = ids.map(place);
  const legs = ids.map((id, i) => leg(i ? ids[i - 1] : "start", id, modes[i] ?? "walk"));
  return { ...initialRouteState(), phase: "done", places, legs };
}
const params = (url: string) => new URL(url).searchParams;

describe("staticMapUrl (바탕 이미지)", () => {
  it("hides POIs, uses ko/JP, 640x640 scale 2, the browser key, no map_id, and draws no pins or lines", () => {
    const p = params(staticMapUrl(done(["a"]), START, { key: "KEY" }));
    expect(p.get("style")).toBe("feature:poi|visibility:off");
    expect(p.get("language")).toBe("ko");
    expect(p.get("region")).toBe("JP");
    expect(p.get("size")).toBe("640x640");
    expect(p.get("scale")).toBe("2");
    expect(p.get("key")).toBe("KEY");
    expect(p.has("map_id")).toBe(false);
    expect(p.has("signature")).toBe(false);
    expect(p.has("markers")).toBe(false);
    expect(p.has("path")).toBe(false);
    expect(p.get("center")).toMatch(/^34\.\d+,135\.\d+$/);
    expect(Number(p.get("zoom"))).toBeGreaterThan(10);
  });

  it("changes after a replace moves the route", () => {
    const s = done(["a", "b"]);
    const after = applyReplace(s, {
      rec_id: "r1", replaced_id: "b", place: place("z", 9),
      route: { type: "route", order: ["a", "z"], legs: [leg("start", "a"), leg("a", "z", "transit_est")] },
      intro: { type: "intro", id: "z", text: "", basis: "template", attribution: null },
    });
    expect(staticMapUrl(after, START, { key: "K" })).not.toBe(staticMapUrl(s, START, { key: "K" }));
    const o = staticOverlay(after, START);
    expect(o.pins.map((p) => p.label)).toEqual(["출발", "1", "2"]);
    expect(o.lines[1]).toMatchObject({ to: "z", dashed: true });
  });
});

describe("이미지 크기 = 지도 칸 비율", () => {
  const size = (w: number, h: number) => params(staticMapUrl(done(["a"]), START, { key: "K", box: { w, h } })).get("size");
  it("긴 변 640, 짧은 변은 비율대로(최소 240), 칸을 모르면 640x640", () => {
    expect(size(1100, 700)).toBe("640x407");
    expect(size(375, 320)).toBe("640x546");
    expect(size(0, 0)).toBe("640x640");
    expect(size(2000, 300)).toBe("640x240");
    expect(size(320, 700)).toBe("293x640");
    expect(params(staticMapUrl(done(["a"]), START, { key: "K" })).get("size")).toBe("640x640");
    expect(params(staticMapUrl(done(["a"]), START, { key: "K", box: { w: 1100, h: 700 } })).get("scale")).toBe("2");
    expect(staticImageSize({ w: 700, h: 700 })).toEqual({ w: 640, h: 640 });
  });
  it("overlay에 이미지 크기가 실리고, 모든 핀·선 점이 이미지 안 여백 48 안쪽에 든다(여러 비율)", () => {
    const s = done(["a", "b", "c", "d"], ["walk", "transit_est", "walk", "walk"]);
    for (const box of [{ w: 1100, h: 700 }, { w: 375, h: 320 }, { w: 2000, h: 300 }, { w: 320, h: 700 }, { w: 0, h: 0 }]) {
      const img = staticImageSize(box);
      const o = staticOverlay(s, START, box);
      expect([o.width, o.height]).toEqual([img.w, img.h]);
      for (const p of [...o.pins, ...o.lines.flatMap((l) => l.points)]) {
        expect(p.x).toBeGreaterThanOrEqual(48 - 1e-6);
        expect(p.x).toBeLessThanOrEqual(img.w - 48 + 1e-6);
        expect(p.y).toBeGreaterThanOrEqual(48 - 1e-6);
        expect(p.y).toBeLessThanOrEqual(img.h - 48 + 1e-6);
      }
    }
  });
});

describe("staticOverlay", () => {
  it("pins S then 1..n in visit order, every point inside the image margin", () => {
    const o = staticOverlay(done(["a", "b", "c"]), START);
    expect(o.pins.map((p) => [p.id, p.label, p.start])).toEqual([["start", "출발", true], ["a", "1", false], ["b", "2", false], ["c", "3", false]]);
    for (const p of o.pins) {
      expect(p.x).toBeGreaterThanOrEqual(40);
      expect(p.x).toBeLessThanOrEqual(STATIC_SIZE - 40);
      expect(p.y).toBeGreaterThanOrEqual(40);
      expect(p.y).toBeLessThanOrEqual(STATIC_SIZE - 40);
    }
    // 북동쪽 장소일수록 오른쪽 위(이미지 y는 아래로 증가)
    expect(o.pins[3].x).toBeGreaterThan(o.pins[1].x);
    expect(o.pins[3].y).toBeLessThan(o.pins[1].y);
  });

  it("draws one line per leg, straight between pins when there is no polyline, dashed only for transit_est", () => {
    const o = staticOverlay(done(["a", "b"], ["walk", "transit_est"]), START);
    expect(o.lines.map((l) => [l.to, l.dashed])).toEqual([["a", false], ["b", true]]);
    expect(o.lines[1].points[0]).toEqual({ x: o.pins[1].x, y: o.pins[1].y });
    expect(o.lines[1].points[1]).toEqual({ x: o.pins[2].x, y: o.pins[2].y });
  });

  it("keeps a single-point route at a high but finite zoom", () => {
    const s = { ...done(["a"]), places: [{ ...place("a", 0), lat: START.lat, lng: START.lng }] };
    const p = params(staticMapUrl(s, START, { key: "K" }));
    expect(p.get("zoom")).toBe("18");
    expect(staticOverlay(s, START).pins[1]).toMatchObject({ x: 320, y: 320 });
  });
});

describe("start가 null이면 (P4)", () => {
  it("출발 핀이 없고(번호 핀만) 선도 장소 구간만으로 그려진다", () => {
    const s = { ...done(["a", "b"]), legs: [leg("a", "b")] };
    const o = staticOverlay(s, null);
    expect(o.pins.map((p) => p.id)).toEqual(["a", "b"]);
    expect(o.pins.some((p) => p.start)).toBe(false);
    expect(o.lines.map((l) => l.to)).toEqual(["b"]);
  });
  it("프레임은 장소만으로 계산: 출발점이 멀리 있을 때와 줌이 다르다", () => {
    const s = done(["a", "b"]);
    const far = { lat: 34.9, lng: 135.9 };
    const z = (st: typeof far | null) => Number(params(staticMapUrl(s, st, { key: "K" })).get("zoom"));
    expect(z(null)).toBeGreaterThan(z(far));
    expect(params(staticMapUrl(s, null, { key: "K" })).get("center")).not.toBe(params(staticMapUrl(s, far, { key: "K" })).get("center"));
  });
});

describe("focusBox / sameFocus", () => {
  const o = staticOverlay(done(["a", "b"]), START);
  it("leg → box of that line, place → box around its pin, none → null", () => {
    const a = o.pins[1], b = o.pins[2];
    expect(focusBox(o, { kind: "leg", to: "b" })).toEqual({
      x0: Math.min(a.x, b.x), y0: Math.min(a.y, b.y), x1: Math.max(a.x, b.x), y1: Math.max(a.y, b.y),
    });
    expect(focusBox(o, { kind: "place", id: "a" })).toEqual({ x0: a.x - 40, y0: a.y - 40, x1: a.x + 40, y1: a.y + 40 });
    expect(focusBox(o, null)).toBeNull();
    expect(focusBox(o, { kind: "place", id: "nope" })).toBeNull();
  });
  it("compares kind and target", () => {
    expect(sameFocus({ kind: "leg", to: "a" }, { kind: "leg", to: "a" })).toBe(true);
    expect(sameFocus({ kind: "leg", to: "a" }, { kind: "place", id: "a" })).toBe(false);
    expect(sameFocus({ kind: "place", id: "a" }, { kind: "place", id: "b" })).toBe(false);
    expect(sameFocus(null, null)).toBe(false);
  });
});
