// 목업 사이트(npm run mock)의 가짜 API: 녹화 응답을 요청마다 돌려 주고, 한도 없이 몇 번이든 결과가 나오는지.
import { describe, expect, it } from "vitest";
import { createSseParser, type ReplaceResponse, type RouteEvent } from "@ai-travel/core";
import { createMockApi } from "../mock/api";
import { mockApiPlugin } from "../mock/plugin";
import recordings from "../mock/recordings.json";

const REQ = { duration: "full", budget: "mid", themes: ["sight", "food"], lesser_known: "mid" } as const;

function parse(body: string): RouteEvent[] {
  const out: RouteEvent[] = [];
  createSseParser((e) => out.push(e)).feed(body);
  return out;
}

describe("목업 API", () => {
  it("도시 목록은 녹화본 그대로", () => {
    expect(createMockApi().cities()).toEqual(recordings.cities);
  });

  it("추천을 30번 해도 늘 accepted → place → route → done(한도 오류 없음), rec_id는 매번 새로", () => {
    const api = createMockApi();
    const ids = new Set<string>();
    for (let i = 0; i < 30; i++) {
      const ev = parse(api.routeEvents(REQ).map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""));
      expect(ev[0].type).toBe("accepted");
      expect(ev.some((e) => e.type === "place")).toBe(true);
      expect(ev.some((e) => e.type === "route")).toBe(true);
      const done = ev.at(-1)!;
      expect(done.type).toBe("done");
      expect(ev.some((e) => e.type === "error")).toBe(false);
      ids.add((done as { rec_id: string }).rec_id);
    }
    expect(ids.size).toBe(30);
  });

  it("같은 조건으로 다시 추천하면 다른 녹화본이 나온다(다시 추천이 바뀌어 보이게)", () => {
    const api = createMockApi();
    const order = (ev: RouteEvent[]) => JSON.stringify(ev.find((e) => e.type === "route"));
    expect(order(api.routeEvents(REQ))).not.toBe(order(api.routeEvents(REQ)));
  });

  it("반나절 요청은 그 조건으로 녹화한 응답", () => {
    const ev = createMockApi().routeEvents({ ...REQ, duration: "half" });
    const rec = recordings.routes.filter((r) => r.duration === "half");
    expect(rec.length).toBeGreaterThan(0);
    const ids = (ev.find((e) => e.type === "route") as { order: string[] }).order;
    expect(rec.some((r) => JSON.stringify((r.events.find((e) => e.type === "route") as { order: string[] }).order) === JSON.stringify(ids))).toBe(true);
  });

  it("P4: 모든 녹화본의 route에 서버가 고른 출발점 start가 있고, 옛 start_point 필드는 없다", () => {
    for (const r of recordings.routes) {
      expect(r).not.toHaveProperty("start_point");
      const route = r.events.find((e) => e.type === "route") as Extract<RouteEvent, { type: "route" }>;
      expect(route.start).toMatchObject({ code: expect.any(String), name_ko: expect.any(String), lat: expect.any(Number), lng: expect.any(Number) });
    }
    const names = new Set(recordings.routes.map((r) => (r.events.find((e) => e.type === "route") as { start: { name_ko: string } }).start.name_ko));
    expect([...names].sort()).toEqual(["난바", "우메다"]);
  });

  it("P4: 장소 검색은 이름(한글·현지어)에 검색어가 든 곳을 limit개까지, 빈 검색어는 없음", () => {
    const api = createMockApi();
    const hit = api.searchPlaces("osaka", "시", 100);
    expect(hit.length).toBeGreaterThan(0);
    for (const h of hit) {
      expect(Object.keys(h).sort()).toEqual(["area", "id", "name_ko", "name_local", "theme"]);
      expect(h.name_ko + h.name_local).toContain("시");
    }
    expect(api.searchPlaces("osaka", "시", 1)).toHaveLength(1);
    expect(api.searchPlaces("osaka", "  ")).toEqual([]);
    expect(api.searchPlaces("osaka", "없는이름zzz")).toEqual([]);
  });

  it("D-080: note가 있으면 done에 applied_note_tags 예시, 없으면 빈 목록(단일·여러 날)", () => {
    const api = createMockApi();
    const tags = (ev: RouteEvent[]) => (ev.find((e) => e.type === "done") as Extract<RouteEvent, { type: "done" }>).applied_note_tags;
    expect(tags(api.routeEvents({ ...REQ, note: "조용한 카페" }))).toEqual(["걷기 적게", "카페 포함"]);
    expect(tags(api.routeEvents(REQ))).toEqual([]);
    expect(tags(api.routeEvents({ ...REQ, note: "  " }))).toEqual([]);
    expect(tags(api.routeEvents({ ...REQ, duration: "multi", days: 2, note: "카페" }))).toEqual(["걷기 적게", "카페 포함"]);
    expect(tags(api.routeEvents({ ...REQ, duration: "multi", days: 2 }))).toEqual([]);
  });

  it("P4: 바꾸기 응답의 route는 start를 유지한다", () => {
    const api = createMockApi();
    const ev = api.routeEvents(REQ);
    const route = ev.find((e) => e.type === "route") as Extract<RouteEvent, { type: "route" }>;
    const r = api.replace({ rec_id: (ev[0] as { rec_id: string }).rec_id, replace_id: route.order[0], kept_ids: route.order, exclude_ids: [] });
    expect(r.route.start).toEqual(route.start);
  });

  it("바꾸기: 루트에 없는 장소로 바꾸고, 순서·구간의 id도 새 장소로", () => {
    const api = createMockApi();
    const ev = api.routeEvents(REQ);
    const rec_id = (ev[0] as { rec_id: string }).rec_id;
    const route = ev.find((e) => e.type === "route") as Extract<RouteEvent, { type: "route" }>;
    const replace_id = route.order[1];
    const r = api.replace({ rec_id, replace_id, kept_ids: route.order, exclude_ids: [] }) as ReplaceResponse;
    expect(r.replaced_id).toBe(replace_id);
    expect(route.order).not.toContain(r.place.id);
    expect(r.route.order[1]).toBe(r.place.id);
    expect(r.route.legs.flatMap((l) => [l.from, l.to])).not.toContain(replace_id);
    expect(r.intro.id).toBe(r.place.id);
  });

  it("바꾸기는 이미 본 장소(exclude_ids)도 피한다", () => {
    const api = createMockApi();
    const ev = api.routeEvents(REQ);
    const route = ev.find((e) => e.type === "route") as Extract<RouteEvent, { type: "route" }>;
    const first = api.replace({ rec_id: "x", replace_id: route.order[0], kept_ids: route.order, exclude_ids: [] }) as ReplaceResponse;
    const second = api.replace({ rec_id: "x", replace_id: route.order[0], kept_ids: route.order, exclude_ids: [first.place.id] }) as ReplaceResponse;
    expect(second.place.id).not.toBe(first.place.id);
  });
});

// 플러그인의 미들웨어를 꺼내 가짜 요청·응답으로 부른다(Vite 서버 없이)
async function callMock(url: string, method = "GET") {
  let mw: ((req: unknown, res: unknown, next: () => void) => void) | undefined;
  const plugin = mockApiPlugin({ placeholderMap: false });
  (plugin.configureServer as (s: unknown) => void)({ middlewares: { use: (f: typeof mw) => { mw = f; } }, config: { logger: { error() {} } } });
  return await new Promise<{ status: number; body: string; passed: boolean }>((resolve) => {
    const res = {
      headersSent: false, status: 0,
      on() {}, writeHead(s: number) { this.status = s; return this; },
      end(b?: string) { resolve({ status: this.status, body: b ?? "", passed: false }); },
    };
    const req = { url, method, [Symbol.asyncIterator]: async function* () {} };
    mw!(req, res, () => resolve({ status: 0, body: "", passed: true }));
  });
}

describe("목업 서버 GET /api/places/search (P4)", () => {
  it("검색어에 맞는 장소를 {id, name_ko, name_local, theme, area}[]로 준다", async () => {
    const some = createMockApi().searchPlaces("osaka", "시", 1)[0];
    const r = await callMock(`/api/places/search?city=osaka&q=${encodeURIComponent(some.name_ko.slice(0, 1))}&limit=3`);
    expect(r.status).toBe(200);
    const items = JSON.parse(r.body) as { id: string }[];
    expect(items.length).toBeGreaterThan(0);
    expect(items.length).toBeLessThanOrEqual(3);
  });
  it("q가 비거나 50자를 넘으면 422(실제 서버와 같게), 50자는 통과", async () => {
    expect((await callMock("/api/places/search?city=osaka&q=")).status).toBe(422);
    expect((await callMock("/api/places/search?city=osaka")).status).toBe(422);
    expect((await callMock(`/api/places/search?city=osaka&q=${"가".repeat(51)}`)).status).toBe(422);
    expect((await callMock(`/api/places/search?city=osaka&q=${"가".repeat(50)}`)).status).toBe(200);
  });
  it("limit은 1~10(기본 8): 범위 밖이면 422", async () => {
    expect((await callMock("/api/places/search?city=osaka&q=가&limit=0")).status).toBe(422);
    expect((await callMock("/api/places/search?city=osaka&q=가&limit=11")).status).toBe(422);
  });
});

describe("목업 API — 여러 날(P5)", () => {
  const MULTI = { duration: "multi", days: 3, trip_date: "2026-12-10", budget: "mid", themes: ["sight"], lesser_known: "mid" } as const;
  const parseEv = (api: ReturnType<typeof createMockApi>, req: Parameters<ReturnType<typeof createMockApi>["routeEvents"]>[0]) =>
    parse(api.routeEvents(req).map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""));

  it("3일: 날마다 place·route·intro에 day가 있고 done.days·relaxed·휴무(day)가 있으며 장소는 날짜 사이 겹치지 않는다", () => {
    const ev = parseEv(createMockApi(), MULTI);
    const routes = ev.filter((e) => e.type === "route") as Extract<RouteEvent, { type: "route" }>[];
    expect(routes.map((r) => r.day)).toEqual([1, 2, 3]);
    expect(routes[0].start).not.toBeNull(); // 1일차는 출발점 있음
    expect(routes[2].start).toBeNull(); // 3일차는 출발점 없음
    expect(routes[1].relaxed).toEqual(["radius"]);
    const all = routes.flatMap((r) => r.order);
    expect(new Set(all).size).toBe(all.length);
    expect(ev.filter((e) => e.type === "place").every((p) => (p as { day?: number }).day != null)).toBe(true);
    const done = ev.at(-1) as Extract<RouteEvent, { type: "done" }>;
    expect(done).toMatchObject({ days: 3, relaxed: ["radius"], must_visit_closed: [{ day: 2, weekday: 5 }] }); // 2026-12-11 = 금요일
  });

  it("날짜별 바꾸기: 그날만 새 장소(day 포함)로, 다른 날과 겹치지 않는다", () => {
    const api = createMockApi();
    const ev = parseEv(api, MULTI);
    const rec = (ev[0] as { rec_id: string }).rec_id;
    const day2 = (ev.filter((e) => e.type === "route") as { order: string[] }[])[1].order;
    const res: ReplaceResponse = api.replace({ rec_id: rec, replace_id: day2[0], kept_ids: day2, exclude_ids: [], day: 2 });
    expect(res.route.day).toBe(2);
    expect(res.place.day).toBe(2);
    const others = (ev.filter((e) => e.type === "route") as { order: string[] }[]).filter((_, i) => i !== 1).flatMap((r) => r.order);
    expect(others).not.toContain(res.place.id);
    expect(res.route.order[0]).toBe(res.place.id);
  });

  it("7일도 만든다(장소 풀을 나눠 날마다 2곳 이상)", () => {
    const routes = parseEv(createMockApi(), { ...MULTI, days: 7 }).filter((e) => e.type === "route") as { order: string[] }[];
    expect(routes).toHaveLength(7);
    expect(routes.every((r) => r.order.length >= 2)).toBe(true);
  });
});
