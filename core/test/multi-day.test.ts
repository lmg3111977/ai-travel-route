import { describe, expect, it } from "vitest";
import { DEFAULT_DAYS, buildRouteRequest, dayDate, defaultConditions, shortDate } from "../src/conditions";
import { EXCLUDE_MAX, type Leg, type Place, type ReplaceResponse, type RouteEvent } from "../src/contract";
import { dayColor, color } from "../src/design-tokens";
import type { DayDraw, MapRenderer } from "../src/map-renderer";
import { applyReplace, buildReplaceRequest } from "../src/replace";
import { drawAll, dayCount, dayPlaces, dayView, initialRouteState, isMultiDay, reduceRoute } from "../src/route-state";
import { staticMapUrlAll, staticOverlayAll, staticOverlay } from "../src/static-map";
import { mustVisitClosedNotice } from "../src/must-visit-notice";
import { buildTimeline } from "../src/timeline";

const place = (id: string, day: number | undefined, lat: number, lng = 135.5): Place => ({
  type: "place", id, name_ko: id, name_local: id, theme: "sight", lat, lng,
  badges: [], price_band: null, closed_unknown: false, google_place_id: null, ...(day != null ? { day } : {}),
});
const leg = (from: string, to: string, mode: Leg["mode"] = "walk"): Leg => ({
  from, to, mode, minutes: 10, meters: 800, polyline: null, estimated: mode === "transit_est", maps_url: null,
});
type RouteMsg = Extract<RouteEvent, { type: "route" }>;
const route = (day: number, ids: string[], extra: Partial<RouteMsg> = {}): RouteMsg => ({
  type: "route", day, order: ids, legs: ids.map((id, i) => leg(i ? ids[i - 1] : "start", id)),
  start: { code: "namba", name_ko: `출발${day}`, lat: 34.66 + day / 100, lng: 135.5 }, region: "kansai", base_city: "osaka", ...extra,
});
const THREE: RouteEvent[] = [
  { type: "accepted", rec_id: "r1" },
  place("a1", 1, 34.60), place("a2", 1, 34.61), place("b1", 2, 34.70), place("b2", 2, 34.71), place("c1", 3, 34.80),
  route(1, ["a2", "a1"]), route(2, ["b1", "b2"], { relaxed: ["radius"] }), route(3, ["c1"]),
  { type: "intro", id: "a1", text: "소개", basis: "template", attribution: null, day: 1 },
  { type: "done", rec_id: "r1", fallback: false, relaxed: ["radius"], days: 3,
    must_visit_closed: [{ id: "b1", name_ko: "B1", weekday: 5, day: 2 }] },
];
const run = (events: RouteEvent[]) => events.reduce(reduceRoute, initialRouteState());

describe("P5 요청 본문", () => {
  it("multi면 days(2~7)를 넣고 반나절·하루는 days 키 자체를 보내지 않는다", () => {
    const base = { turnstile_token: null, exclude_ids: [] };
    const multi = buildRouteRequest({ ...defaultConditions(), duration: "multi", days: 4 }, base);
    expect(multi).toMatchObject({ duration: "multi", days: 4 });
    expect("regions" in multi).toBe(false);
    for (const duration of ["half", "full"] as const) {
      const b = buildRouteRequest({ ...defaultConditions(), duration, days: 4 }, base);
      expect("days" in b).toBe(false);
    }
    expect("days" in buildRouteRequest(defaultConditions(), base)).toBe(false);
    expect(buildRouteRequest({ ...defaultConditions(), duration: "multi", days: null }, base).days).toBe(DEFAULT_DAYS);
    expect(buildRouteRequest({ ...defaultConditions(), duration: "multi", days: 99 }, base).days).toBe(7);
  });
  it("본 장소가 40을 넘으면 오래된 것부터 잘라 최신 40개만 보낸다(7일×7곳=49)", () => {
    const ids = Array.from({ length: 49 }, (_, i) => `pl_${i}`);
    const b = buildRouteRequest({ ...defaultConditions(), duration: "multi", days: 7 }, { turnstile_token: null, exclude_ids: ids });
    expect(b.exclude_ids).toHaveLength(EXCLUDE_MAX);
    expect(b.exclude_ids![0]).toBe("pl_9");
    expect(b.exclude_ids![39]).toBe("pl_48");
  });
  it("날짜 계산: d일차 = trip_date + d − 1", () => {
    expect(dayDate("2026-12-30", 3)).toBe("2027-01-01");
    expect(shortDate("2026-12-10")).toBe("12/10(목)");
  });
});

describe("P5 여러 날 상태", () => {
  const s = run(THREE);
  it("날마다 route를 따로 두고 단일 루트 필드는 건드리지 않는다", () => {
    expect(isMultiDay(s)).toBe(true);
    expect(dayCount(s)).toBe(3);
    expect(s.dayRoutes.map((d) => d.day)).toEqual([1, 2, 3]);
    expect(s.dayRoutes[1]).toMatchObject({ relaxed: ["radius"], region: "kansai", baseCity: "osaka" });
    expect(s.legs).toEqual([]);
    expect(s.start).toBeNull();
    expect(s.places.map((p) => p.id)).toEqual(["a1", "a2", "b1", "b2", "c1"]); // 도착 순서 그대로
    expect(dayPlaces(s, 1).map((p) => p.id)).toEqual(["a2", "a1"]); // 날마다 방문 순서
  });
  it("dayView는 그날만 단일 루트 모양으로 보여 준다(시간표·지도 코드 재사용)", () => {
    const v = dayView(s, 2);
    expect(v.places.map((p) => p.id)).toEqual(["b1", "b2"]);
    expect(v.start?.name_ko).toBe("출발2");
    expect(v.relaxed).toEqual(["radius"]);
    expect(buildTimeline(v).filter((r) => r.kind === "stop")).toHaveLength(2);
    expect(dayView(s, 1).relaxed).toEqual([]);
  });
  it("전역 done.relaxed·휴무는 그대로 받고, 단일 루트(day 없음)는 isMultiDay false", () => {
    expect(s.relaxed).toEqual(["radius"]);
    expect(s.mustVisitClosed).toEqual([{ id: "b1", name_ko: "B1", weekday: 5, day: 2 }]);
    const single = run([place("x", undefined, 34.6), { type: "route", order: ["x"], legs: [leg("start", "x")] }, { type: "done", rec_id: "r", fallback: false }]);
    expect(isMultiDay(single)).toBe(false);
    expect(single.dayRoutes).toEqual([]);
    expect(single.daysTotal).toBeNull();
  });
});

describe("P5 날짜별 바꾸기", () => {
  const s = run(THREE);
  const res = (day: number): ReplaceResponse => ({
    rec_id: "r1", replaced_id: "b1", place: place("b9", undefined, 34.72), intro: { type: "intro", id: "b9", text: "새", basis: "template", attribution: null },
    route: route(day, ["b9", "b2"]),
  });
  it("현재 탭의 day와 그날 장소 id만 kept_ids로 보낸다", () => {
    expect(buildReplaceRequest(s, "r1", "b1", ["x"], 2)).toEqual({ rec_id: "r1", replace_id: "b1", kept_ids: ["b1", "b2"], exclude_ids: ["x"], day: 2 });
    const single = run([place("x", undefined, 34.6), place("y", undefined, 34.6)]);
    const req = buildReplaceRequest(single, "r", "x", [], null);
    expect(req.kept_ids).toEqual(["x", "y"]);
    expect("day" in req).toBe(false);
  });
  it("그날의 장소·소개·루트만 바꾸고 다른 날·다른 날 휴무는 건드리지 않는다", () => {
    const withOther = { ...s, mustVisitClosed: [...s.mustVisitClosed, { id: "a1", name_ko: "A1", weekday: 4, day: 1 }] };
    const n = applyReplace(withOther, res(2), 2);
    expect(dayPlaces(n, 2).map((p) => p.id)).toEqual(["b9", "b2"]);
    expect(dayPlaces(n, 2)[0].day).toBe(2);
    expect(dayPlaces(n, 1).map((p) => p.id)).toEqual(["a2", "a1"]);
    expect(n.dayRoutes[0]).toBe(withOther.dayRoutes[0]);
    expect(n.mustVisitClosed).toEqual([{ id: "a1", name_ko: "A1", weekday: 4, day: 1 }]); // day+id 일치만 지움
    expect(n.intros.b9?.text).toBe("새");
    expect(n.dayRoutes[1].relaxed).toEqual(["radius"]); // 응답 route에 relaxed가 없으면 그날 값을 그대로 둔다
  });
  it("다른 날의 같은 id 휴무 줄은 남긴다(day 불일치)", () => {
    const only = { ...s, mustVisitClosed: [{ id: "b1", name_ko: "B1", weekday: 5, day: 3 }] };
    expect(applyReplace(only, res(2), 2).mustVisitClosed).toHaveLength(1);
  });
});

describe("P5 휴무 줄(여러 날)", () => {
  it("day가 있으면 '{이름} — {d}일차 {M/D}({요일}) 휴무', 문장은 그 날짜의 카드로", () => {
    const n = mustVisitClosedNotice([{ id: "a", name_ko: "도톤보리", weekday: 5, day: 2 }], "2026-12-10")!;
    expect(n.items).toEqual(["도톤보리 — 2일차 12/11(금) 휴무"]);
    expect(n.detail).toBe("루트에는 그대로 넣었어요. 그 날짜의 카드에서 [다른 곳으로 바꾸기]를 눌러 바꿀 수 있어요.");
    expect(mustVisitClosedNotice([{ id: "a", name_ko: "A", weekday: 1, day: 3 }], "2026-12-30")!.items).toEqual(["A — 3일차 1/1(월) 휴무"]);
  });
});

describe("P5 [전체] 지도", () => {
  const s = run(THREE);
  it("모든 날을 감싸는 이미지 1장 주소와 날짜별 색 덧그림", () => {
    const url = new URL(staticMapUrlAll(s, { key: "K" }));
    expect(url.searchParams.get("style")).toBe("feature:poi|visibility:off");
    const o = staticOverlayAll(s);
    expect(o.pins.filter((p) => p.start).map((p) => p.id)).toEqual(["start-1", "start-2", "start-3"]);
    const nums = o.pins.filter((p) => !p.start);
    expect(nums.map((p) => `${p.day}:${p.label}`)).toEqual(["1:1", "1:2", "2:1", "2:2", "3:1"]); // 날마다 ①부터
    expect(new Set(nums.map((p) => p.color))).toEqual(new Set([dayColor(1), dayColor(2), dayColor(3)]));
    expect(o.lines.every((l) => l.color === dayColor(l.day!))).toBe(true);
    // 모든 점이 이미지 안(여백 48px 이상)
    const w = o.width!, h = o.height!;
    for (const p of [...o.pins, ...o.lines.flatMap((l) => l.points)]) {
      expect(p.x).toBeGreaterThanOrEqual(47); expect(p.x).toBeLessThanOrEqual(w - 47);
      expect(p.y).toBeGreaterThanOrEqual(47); expect(p.y).toBeLessThanOrEqual(h - 47);
    }
  });
  it("한 날만 보는 덧그림은 단일 루트와 같은 코드(색 없음)", () => {
    const o = staticOverlay(dayView(s, 2), { lat: 34.68, lng: 135.5 });
    expect(o.pins.some((p) => p.color)).toBe(false);
    expect(o.pins.filter((p) => !p.start).map((p) => p.label)).toEqual(["1", "2"]);
  });
  it("drawAll은 clear 뒤 showAll로 모든 날을 날짜 색과 함께 넘긴다", () => {
    let seen: DayDraw[] = [];
    const calls: string[] = [];
    const r = { clear: () => calls.push("clear"), showAll: (d: DayDraw[]) => { calls.push("showAll"); seen = d; } } as unknown as MapRenderer;
    drawAll(r, s);
    expect(calls).toEqual(["clear", "showAll"]);
    expect(seen.map((d) => [d.day, d.color, d.places.length])).toEqual([[1, color.route, 2], [2, color.day2, 2], [3, color.day3, 1]]);
    expect(seen[0].startName).toBe("출발1");
  });
});
