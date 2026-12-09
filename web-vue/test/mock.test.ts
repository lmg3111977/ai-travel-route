// 목업 사이트(npm run mock)의 가짜 API: 녹화 응답을 요청마다 돌려 주고, 한도 없이 몇 번이든 결과가 나오는지.
import { describe, expect, it } from "vitest";
import { createSseParser, type ReplaceResponse, type RouteEvent } from "@ai-travel/core";
import { createMockApi } from "../mock/api";
import recordings from "../mock/recordings.json";

const REQ = { duration: "full", start_point: "namba", budget: "mid", themes: ["sight", "food"], lesser_known: "mid" } as const;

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

  it("반나절·우메다 요청은 그 조건으로 녹화한 응답", () => {
    const ev = createMockApi().routeEvents({ ...REQ, duration: "half", start_point: "umeda" });
    const rec = recordings.routes.filter((r) => r.duration === "half" && r.start_point === "umeda");
    expect(rec.length).toBeGreaterThan(0);
    const ids = (ev.find((e) => e.type === "route") as { order: string[] }).order;
    expect(rec.some((r) => JSON.stringify((r.events.find((e) => e.type === "route") as { order: string[] }).order) === JSON.stringify(ids))).toBe(true);
  });

  it("바꾸기: 루트에 없는 장소로 바꾸고, 순서·구간·타임라인의 id도 새 장소로", () => {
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
    expect(r.route.timeline.map((t) => t.id)).not.toContain(replace_id);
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
