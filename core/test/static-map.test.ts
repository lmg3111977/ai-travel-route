import { describe, expect, it } from "vitest";
import { STATIC_MAP_MAX_URL, staticMapUrl } from "../src/static-map";
import { initialRouteState, type RouteState } from "../src/route-state";
import { applyReplace } from "../src/replace";
import type { Leg, Place } from "../src/contract";

const START = { lat: 34.6662, lng: 135.5013 };
const place = (id: string, i: number): Place => ({
  type: "place", id, name_ko: id, name_local: id, theme: "sight", lat: 34.6 + i / 100, lng: 135.5 + i / 100,
  badges: [], stay_min: 60, price_band: null, closed_unknown: false, google_place_id: null,
});
const leg = (from: string, to: string, mode: Leg["mode"] = "walk"): Leg => ({
  from, to, mode, minutes: 10, meters: 800, polyline: mode === "walk" ? "_p~iF~ps|U_ulLnnqC" : null,
  estimated: mode === "transit_est", maps_url: null,
});
function done(ids: string[], modes: Leg["mode"][] = []): RouteState {
  const places = ids.map(place);
  const legs = ids.map((id, i) => leg(i ? ids[i - 1] : "start", id, modes[i] ?? "walk"));
  return { ...initialRouteState(), phase: "done", places, legs };
}
const params = (url: string) => new URL(url).searchParams;

describe("staticMapUrl", () => {
  it("labels places 1..n in visit order and the start S", () => {
    const p = params(staticMapUrl(done(["a", "b", "c"]), START, { key: "K" }));
    const markers = p.getAll("markers");
    expect(markers[0]).toMatch(/label:S\|34\.6662,135\.5013$/);
    expect(markers.slice(1).map((m) => m.match(/label:(\w)/)![1])).toEqual(["1", "2", "3"]);
    expect(markers[2]).toMatch(/\|34\.61,135\.51$/); // 2번 = b
  });

  it("draws straight blue lines between points, orange only for transit_est", () => {
    const p = params(staticMapUrl(done(["a", "b", "c"], ["walk", "transit_est", "walk"]), START, { key: "K" }));
    const paths = p.getAll("path");
    expect(paths).toHaveLength(3);
    expect(paths.map((s) => s.match(/color:0x(\w{6})/)![1])).toEqual(["1a73e8", "e8710a", "1a73e8"]);
    expect(paths[0]).toBe("color:0x1a73e8ff|weight:4|34.6662,135.5013|34.6,135.5"); // 폴리라인이 아닌 두 점 직선
  });

  it("hides POIs, uses ko/JP, 640x640 scale 2, the browser key and no map_id", () => {
    const p = params(staticMapUrl(done(["a"]), START, { key: "KEY" }));
    expect(p.get("style")).toBe("feature:poi|visibility:off");
    expect(p.get("language")).toBe("ko");
    expect(p.get("region")).toBe("JP");
    expect(p.get("size")).toBe("640x640");
    expect(p.get("scale")).toBe("2");
    expect(p.get("key")).toBe("KEY");
    expect(p.has("map_id")).toBe(false);
    expect(p.has("signature")).toBe(false);
  });

  it("stays within the URL limit at the 7-place maximum", () => {
    const ids = ["c01", "c02", "c03", "c04", "c05", "c06", "c07"];
    const url = staticMapUrl(done(ids, ids.map((_, i) => (i % 2 ? "transit_est" : "walk"))), START, { key: "x".repeat(39) });
    expect(url.length).toBeLessThanOrEqual(STATIC_MAP_MAX_URL);
    expect(params(url).getAll("markers")).toHaveLength(8);
  });

  it("reflects the new place after a replace", () => {
    const s = done(["a", "b"]);
    const before = staticMapUrl(s, START, { key: "K" });
    const after = staticMapUrl(applyReplace(s, {
      rec_id: "r1", replaced_id: "b", place: place("z", 9),
      route: { type: "route", order: ["a", "z"], legs: [leg("start", "a"), leg("a", "z", "transit_est")], timeline: [] },
      intro: { type: "intro", id: "z", text: "", basis: "template", attribution: null },
    }), START, { key: "K" });
    expect(after).not.toBe(before);
    expect(params(after).getAll("markers")[2]).toMatch(/label:2\|34\.69,135\.59$/);
    expect(params(after).getAll("path")[1]).toMatch(/^color:0xe8710aff\|.*\|34\.69,135\.59$/);
  });
});
