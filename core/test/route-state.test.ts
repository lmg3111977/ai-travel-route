import { describe, expect, it } from "vitest";
import { drawState, initialRouteState, reduceRoute, STAGES, stageLabel } from "../src/route-state";
import type { MapRenderer } from "../src/map-renderer";
import { defaultTripDate, maxTripDate, fetchCities } from "../src/conditions";
import { errorNotice } from "../src/notices";
import type { Place, RouteEvent } from "../src/contract";

const place = (id: string): Place => ({
  type: "place", id, name_ko: id, name_local: id, theme: "sight", lat: 34.6, lng: 135.5,
  badges: [], price_band: null, closed_unknown: false, google_place_id: null,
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
      { type: "route", order: ["b", "a"], legs: [] },
      { type: "intro", id: "b", text: "소개", basis: "template", attribution: null },
      { type: "done", rec_id: "r1", fallback: true },
    ]);
    expect(s.places.map((p) => p.id)).toEqual(["b", "a"]);
    expect(s.intros.b.text).toBe("소개");
    expect(s.phase).toBe("done");
    expect(s.fallback).toBe(true);
  });

  it("keeps the applied note tags from done (D-080): empty · up to 5 · old server without the field", () => {
    expect(initialRouteState().appliedNoteTags).toEqual([]); // 새 추천 시작
    const done = (extra: object): RouteEvent => ({ type: "done", rec_id: "r1", fallback: false, ...extra }) as RouteEvent;
    expect(run([done({ applied_note_tags: [] })]).appliedNoteTags).toEqual([]);
    const five = ["a", "b", "c", "d", "e"];
    expect(run([done({ applied_note_tags: five })]).appliedNoteTags).toEqual(five);
    expect(run([done({})]).appliedNoteTags).toEqual([]); // 필드 없는 옛 응답
    expect(run([{ type: "accepted", rec_id: "r1" }, { type: "stage", name: "filtering" }]).appliedNoteTags).toEqual([]); // done 전
  });

  it("remembers when the note could not be used (R1, D-058)", () => {
    const s = run([{ type: "done", rec_id: "r1", fallback: false, note_unused: true }]);
    expect(s.noteUnused).toBe(true);
    expect(run([{ type: "done", rec_id: "r1", fallback: false }]).noteUnused).toBe(false); // 예전 서버
    expect(run([{ type: "done", rec_id: "r1", fallback: false }]).relaxed).toEqual([]); // relaxed 없는 옛 응답
    expect(run([{ type: "done", rec_id: "r1", fallback: false, relaxed: ["radius", "count"] }]).relaxed).toEqual(["radius", "count"]);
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

describe("P4 start · 꼭 갈 곳 안내", () => {
  const sp = { code: "umeda", name_ko: "우메다", lat: 34.7025, lng: 135.4959 };
  it("초기 상태: start null · 안내 빈 목록", () => {
    const s = initialRouteState();
    expect([s.start, s.mustVisitClosed, s.mustVisitUnmatched]).toEqual([null, [], []]);
  });
  it("route 이벤트의 start를 저장하고, 없으면 null", () => {
    expect(run([place("a"), { type: "route", order: ["a"], legs: [], start: sp }]).start).toEqual(sp);
    expect(run([place("a"), { type: "route", order: ["a"], legs: [] }]).start).toBeNull();
    expect(run([place("a"), { type: "route", order: ["a"], legs: [], start: null }]).start).toBeNull();
  });
  it("done 이벤트의 must_visit_closed·must_visit_unmatched를 저장하고, 없으면 빈 목록", () => {
    const closed = [{ id: "pl_x", name_ko: "엑스", weekday: 3 }];
    const s = run([{ type: "done", rec_id: "r", fallback: false, must_visit_closed: closed, must_visit_unmatched: ["없는곳"] }]);
    expect(s.mustVisitClosed).toEqual(closed);
    expect(s.mustVisitUnmatched).toEqual(["없는곳"]);
    const old = run([{ type: "done", rec_id: "r", fallback: false }]);
    expect([old.mustVisitClosed, old.mustVisitUnmatched]).toEqual([[], []]);
  });
});

describe("drawState (map loaded after places arrived)", () => {
  function recorder() {
    const calls: string[] = [];
    const r: MapRenderer = {
      addPlace: (p) => calls.push(`add:${p.id}`),
      removePlace: (id) => calls.push(`remove:${id}`),
      showAll: () => calls.push("showAll"),
      showRoute: (_paths, order, start, name) => calls.push(`route:${order.join(",")}${start ? `@${name ?? ""}` : ":nostart"}`),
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
      { type: "route", order: ["b", "a"], legs: [leg("start", "b"), leg("b", "a")] }]);
    drawState(r, s, start);
    expect(calls).toEqual(["clear", "add:b", "add:a", "route:b,a@"]);
  });

  it("출발 이름을 showRoute에 넘기고, start가 null이면 출발 없이 그린다", () => {
    const leg = (from: string, to: string) => ({
      from, to, mode: "walk" as const, minutes: 5, meters: 300, polyline: null, estimated: false, maps_url: null,
    });
    const s = run([place("a"), place("b"), { type: "route", order: ["a", "b"], legs: [leg("a", "b")] }]);
    const named = recorder();
    drawState(named.r, s, start, "난바");
    expect(named.calls.at(-1)).toBe("route:a,b@난바");
    const none = recorder();
    drawState(none.r, s, null);
    expect(none.calls.at(-1)).toBe("route:a,b:nostart");
  });
});
