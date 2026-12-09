import { describe, expect, it } from "vitest";
import { initialRouteState, reduceRoute } from "../src/route-state";
import { buildTimeline, decodePolyline, legPaths, placeMapsUrl } from "../src/timeline";
import type { Leg, Place, RouteEvent } from "../src/contract";

const place = (id: string, lat = 34.67, lng = 135.5, gid: string | null = null): Place => ({
  type: "place", id, name_ko: `${id} 한글`, name_local: `${id} 現地`, theme: "sight", lat, lng,
  badges: [], price_band: null, closed_unknown: false, google_place_id: gid,
});
const leg = (from: string, to: string, over: Partial<Leg> = {}): Leg => ({
  from, to, mode: "walk", minutes: 10, meters: 700, polyline: null, estimated: false, maps_url: "https://maps/x", ...over,
});
const START = { lat: 34.6662, lng: 135.5013 };

function routed(): ReturnType<typeof initialRouteState> {
  const events: RouteEvent[] = [
    place("a", 34.67, 135.50), place("b", 34.70, 135.49),
    {
      type: "route", order: ["a", "b"],
      legs: [
        leg("start", "a", { polyline: "_p~iF~ps|U_ulLnnqC_mqNvxq`@" }),
        leg("a", "b", { mode: "transit_est", minutes: 19, meters: 4500, estimated: true, maps_url: "https://maps/t" }),
      ],
    },
    { type: "intro", id: "a", text: "소개 a", basis: "template", attribution: null },
  ];
  return events.reduce(reduceRoute, initialRouteState());
}

describe("decodePolyline", () => {
  it("decodes the Google reference example", () => {
    expect(decodePolyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")).toEqual([
      { lat: 38.5, lng: -120.2 }, { lat: 40.7, lng: -120.95 }, { lat: 43.252, lng: -126.453 },
    ]);
  });
  it("returns an empty path for an empty string", () => {
    expect(decodePolyline("")).toEqual([]);
  });
});

describe("buildTimeline", () => {
  it("alternates start → leg → stop in route order with intro and no times (D-071 ⑩)", () => {
    const rows = buildTimeline(routed());
    expect(rows.map((r) => r.kind)).toEqual(["start", "leg", "stop", "leg", "stop"]);
    expect(rows[0]).toEqual({ kind: "start" });
    const [, walk, a, transit, b] = rows;
    if (walk.kind !== "leg" || a.kind !== "stop" || transit.kind !== "leg" || b.kind !== "stop") throw new Error("shape");
    expect(walk.leg.mode).toBe("walk");
    expect(Object.keys(a).sort()).toEqual(["index", "intro", "kind", "place"]);
    expect(a.index).toBe(1);
    expect(a.place.id).toBe("a");
    expect(a.intro?.text).toBe("소개 a");
    expect(transit.leg.estimated).toBe(true);
    expect(b.index).toBe(2);
    expect(b.intro).toBeUndefined();
  });

  it("still lists every stop when an older server also sends timeline times", () => {
    const old = { type: "route", order: ["a"], legs: [leg("start", "a")],
      timeline: [{ id: "a", arrive: "10:10", depart: "11:10" }] } as unknown as RouteEvent;
    const rows = buildTimeline([place("a", 34.67, 135.5), old].reduce(reduceRoute, initialRouteState()));
    expect(rows.map((r) => r.kind)).toEqual(["start", "leg", "stop"]);
  });

  it("is empty before the route event", () => {
    expect(buildTimeline([place("a")].reduce(reduceRoute, initialRouteState()))).toEqual([]);
  });
});

describe("legPaths", () => {
  it("draws walk polylines solid, failed walks as solid straight lines, transit estimates dashed", () => {
    const s = routed();
    const paths = legPaths([...s.legs, leg("b", "a")], s.places, START);
    expect(paths[0]).toMatchObject({ dashed: false, estimated: false });
    expect(paths[0].path).toHaveLength(3); // 디코딩한 폴리라인
    expect(paths[1]).toEqual({
      to: "b", dashed: true, estimated: true, path: [{ lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.49 }],
    });
    expect(paths[2]).toMatchObject({ dashed: false, path: [{ lat: 34.7, lng: 135.49 }, { lat: 34.67, lng: 135.5 }] });
  });

  it("starts the first leg at the start point and skips legs with unknown places", () => {
    const paths = legPaths([leg("start", "a"), leg("a", "zzz")], [place("a", 34.67, 135.5)], START);
    expect(paths).toHaveLength(1);
    expect(paths[0].path[0]).toEqual(START);
  });
});

describe("placeMapsUrl", () => {
  it("uses place_id when known, otherwise coordinates", () => {
    expect(placeMapsUrl(place("a", 34.67, 135.5, "ChIJx"))).toBe(
      "https://www.google.com/maps/search/?api=1&query=a%20%E7%8F%BE%E5%9C%B0&query_place_id=ChIJx");
    expect(placeMapsUrl(place("a", 34.67, 135.5))).toBe("https://www.google.com/maps/search/?api=1&query=34.67%2C135.5");
  });
});
