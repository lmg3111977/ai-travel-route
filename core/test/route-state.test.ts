import { describe, expect, it } from "vitest";
import { drawState, initialRouteState, reduceRoute, STAGES, stageLabel } from "../src/route-state";
import type { MapRenderer } from "../src/map-renderer";
import { clampStartTime, defaultTripDate, latestStartTime, maxTripDate, fetchCities } from "../src/conditions";
import { errorNotice } from "../src/notices";
import type { Place, RouteEvent } from "../src/contract";

const place = (id: string): Place => ({
  type: "place", id, name_ko: id, name_local: id, theme: "sight", lat: 34.6, lng: 135.5,
  badges: [], stay_min: 60, price_band: null, closed_unknown: false, google_place_id: null,
});

function run(events: RouteEvent[]) {
  return events.reduce(reduceRoute, initialRouteState());
}

describe("reduceRoute", () => {
  it("tracks rec_id, current stage and places in arrival order", () => {
    const s = run([
      { type: "accepted", rec_id: "r1" },
      { type: "stage", name: "filtering" },
      { type: "stage", name: "selecting" },
      place("a"), place("b"),
    ]);
    expect(s.recId).toBe("r1");
    expect(s.stage).toBe("selecting");
    expect(s.places.map((p) => p.id)).toEqual(["a", "b"]);
    expect(s.phase).toBe("waiting");
  });

  it("ignores a stage the screen no longer shows (D-068: old server's checking)", () => {
    const s = run([{ type: "stage", name: "selecting" }, { type: "stage", name: "checking" }]);
    expect(s.stage).toBe("selecting");
    expect(STAGES).not.toContain("checking");
  });

  it("drops removed places and remembers why", () => {
    const s = run([place("a"), place("b"), { type: "place_removed", id: "a", reason: "closed" }]);
    expect(s.places.map((p) => p.id)).toEqual(["b"]);
    expect(s.removed).toEqual([{ id: "a", name_ko: "a", reason: "closed" }]);
  });

  it("orders places by route and keeps intros by id", () => {
    const s = run([
      place("a"), place("b"),
      { type: "route", order: ["b", "a"], legs: [], timeline: [] },
      { type: "intro", id: "b", text: "소개", basis: "template", attribution: null },
      { type: "done", rec_id: "r1", fallback: true },
    ]);
    expect(s.places.map((p) => p.id)).toEqual(["b", "a"]);
    expect(s.intros.b.text).toBe("소개");
    expect(s.phase).toBe("done");
    expect(s.fallback).toBe(true);
  });

  it("remembers when the note could not be used (R1, D-058)", () => {
    const s = run([{ type: "done", rec_id: "r1", fallback: false, note_unused: true }]);
    expect(s.noteUnused).toBe(true);
    expect(run([{ type: "done", rec_id: "r1", fallback: false }]).noteUnused).toBe(false); // 예전 서버
  });

  it("ends on error", () => {
    const s = run([{ type: "error", code: "NOT_ENOUGH_CANDIDATES", hint: "테마를 하나 더" }]);
    expect(s.phase).toBe("error");
    expect(s.error).toEqual({ code: "NOT_ENOUGH_CANDIDATES", hint: "테마를 하나 더" });
  });

  it("does not mutate the previous state", () => {
    const a = initialRouteState();
    const b = reduceRoute(a, place("x"));
    expect(a.places).toEqual([]);
    expect(b.places).toHaveLength(1);
  });
});

describe("stages", () => {
  it("has a Korean label for every server stage", () => {
    expect(STAGES).toEqual(["filtering", "selecting", "routing", "writing"]);
    for (const s of STAGES) expect(stageLabel(s)).toMatch(/[가-힣]/);
  });
});

describe("conditions", () => {
  it("defaults trip date to tomorrow in JST (D-028)", () => {
    // 2026-12-07 23:30 JST = 14:30 UTC → 내일은 12-08
    expect(defaultTripDate(new Date("2026-12-07T14:30:00Z"))).toBe("2026-12-08");
    // 2026-12-07 00:30 JST = 12-06 15:30 UTC → JST 기준으로 내일은 12-08
    expect(defaultTripDate(new Date("2026-12-06T15:30:00Z"))).toBe("2026-12-08");
  });

  it("allows up to 90 days ahead", () => {
    expect(maxTripDate(new Date("2026-12-07T03:00:00Z"))).toBe("2027-03-07");
  });

  it("fetches cities", async () => {
    const fake = (async (url: string) => {
      expect(url).toBe("http://api/api/cities");
      return new Response(JSON.stringify([{ code: "osaka", name_ko: "오사카", bbox: {}, start_points: {} }]));
    }) as unknown as typeof fetch;
    const cities = await fetchCities("http://api/", { fetch: fake });
    expect(cities[0].code).toBe("osaka");
  });

  it("maps error codes to Korean messages", () => {
    expect(errorNotice("DAILY_CAP").title).toMatch(/오늘/);  // errorMessage → errorNotice(S5)
    expect(errorNotice("NOT_ENOUGH_CANDIDATES", "힌트").detail).toContain("힌트");
  });
});

describe("unknown server values (server deployed before the front)", () => {
  it("ignores an unknown event type instead of breaking the state", () => {
    const s0 = run([{ type: "accepted", rec_id: "r1" }]);
    const s1 = reduceRoute(s0, { type: "brand_new_event", x: 1 } as unknown as RouteEvent);
    expect(s1).toBe(s0);
  });

  it("shows an unknown error code as a generic retry notice", () => {
    const n = errorNotice("SOMETHING_NEW" as never, "");
    expect(n.kind).toBe("retry");
    expect(n.title.length).toBeGreaterThan(0);
  });
});

describe("drawState (map loaded after places arrived)", () => {
  function recorder() {
    const calls: string[] = [];
    const r: MapRenderer = {
      addPlace: (p) => calls.push(`add:${p.id}`),
      removePlace: (id) => calls.push(`remove:${id}`),
      showRoute: (_paths, order) => calls.push(`route:${order.join(",")}`),
      clear: () => calls.push("clear"),
      focus: () => calls.push("focus"),
      resetView: () => calls.push("reset"),
    };
    return { r, calls };
  }
  const start = { lat: 34.66, lng: 135.5 };

  it("redraws pins already received", () => {
    const { r, calls } = recorder();
    drawState(r, run([place("a"), place("b")]), start);
    expect(calls).toEqual(["clear", "add:a", "add:b"]);
  });

  it("redraws the route when it already came", () => {
    const { r, calls } = recorder();
    const leg = (from: string, to: string) => ({
      from, to, mode: "walk" as const, minutes: 5, meters: 300, polyline: null, estimated: false, maps_url: null,
    });
    const s = run([place("a"), place("b"),
      { type: "route", order: ["b", "a"], legs: [leg("start", "b"), leg("b", "a")], timeline: [] }]);
    drawState(r, s, start);
    expect(calls).toEqual(["clear", "add:b", "add:a", "route:b,a"]);
  });
});

describe("출발 시각 상한(D-043)", () => {
  it("기간별 상한: 하루 14:00·반나절 18:00", () => {
    expect(latestStartTime("full")).toBe("14:00");
    expect(latestStartTime("half")).toBe("18:00");
  });
  it("상한을 넘으면 상한으로 당기고, 안이면 그대로", () => {
    expect(clampStartTime("17:00", "full")).toBe("14:00");
    expect(clampStartTime("10:00", "full")).toBe("10:00");
    expect(clampStartTime("18:00", "half")).toBe("18:00");
  });
});
