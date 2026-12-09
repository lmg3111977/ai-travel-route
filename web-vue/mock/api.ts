// 목업 사이트의 가짜 API(순수 함수). 응답은 로컬 가짜 백엔드에서 녹화한 recordings.json(mock/record.mjs)을 돌려 쓴다.
// 한도·Turnstile·Claude·구글을 거치지 않으니 몇 번이든 같은 모양의 결과가 나온다. 개발 서버(npm run mock)에서만 쓰인다.
import type { City, Place, PlaceSearchItem, ReplaceRequest, ReplaceResponse, RouteEvent, RouteRequest } from "@ai-travel/core";
import recordings from "./recordings.json" with { type: "json" };

type Recording = { duration: string; events: RouteEvent[] };
type RouteMsg = Extract<RouteEvent, { type: "route" }>;

export function createMockApi() {
  const routes = recordings.routes as Recording[];
  const pool = new Map<string, Place>();
  for (const r of routes) for (const e of r.events) if (e.type === "place") pool.set(e.id, e);
  const turn = new Map<string, number>(); // 조건마다 다음에 줄 녹화본 번호
  const byRec = new Map<string, RouteMsg>(); // rec_id → 지금 루트(바꾸기를 여러 번 해도 구간이 이어지게, 최근 200개)
  let seq = 0;
  let pick = 0;
  const remember = (rec_id: string, m: RouteMsg) => {
    byRec.set(rec_id, m);
    if (byRec.size > 200) byRec.delete(byRec.keys().next().value!);
  };

  return {
    cities: () => recordings.cities as City[],

    /** 조건(일정 길이)에 맞는 녹화본을 차례로 돌려 준다(출발점은 녹화본이 가진 서버 선택 start). rec_id는 요청마다 새로.
     * must_visit은 목업에서 쓰지 않는다(녹화본 그대로). */
    routeEvents(req: Pick<RouteRequest, "duration"> & Partial<Pick<RouteRequest, "must_visit">>): RouteEvent[] {
      const key = req.duration;
      const same = routes.filter((r) => r.duration === key);
      const list = same.length ? same : routes;
      const n = turn.get(key) ?? 0;
      turn.set(key, n + 1);
      const rec_id = `mock-${++seq}`;
      const events = list[n % list.length].events.map((e) => ("rec_id" in e ? { ...e, rec_id } : e));
      const m = events.find((e): e is RouteMsg => e.type === "route");
      if (m) remember(rec_id, m);
      return events;
    },

    /** 장소 검색(P4): 녹화본에 나온 장소 중 이름(한글·현지어)에 검색어가 들어간 곳을 앞에서부터 limit개. 지역은 목업에 없어 null. */
    searchPlaces(_city: string, q: string, limit = 8): PlaceSearchItem[] {
      const needle = q.trim().toLowerCase();
      if (!needle) return [];
      return [...pool.values()]
        .filter((p) => p.name_ko.toLowerCase().includes(needle) || p.name_local.toLowerCase().includes(needle))
        .slice(0, limit)
        .map((p) => ({ id: p.id, name_ko: p.name_ko, name_local: p.name_local, theme: p.theme, area: null }));
    },

    /** 바꾸기: 녹화본 전체의 다른 장소 중 루트·이미 본 장소에 없는 곳으로 바꾸고, 구간 이동시간은 그대로 둔다. */
    replace(req: ReplaceRequest): ReplaceResponse {
      const avoid = new Set([...req.kept_ids, ...req.exclude_ids, req.replace_id]);
      const free = [...pool.values()].filter((p) => !avoid.has(p.id));
      const place = free.length ? free[pick++ % free.length] : [...pool.values()].find((p) => p.id !== req.replace_id)!;
      const sw = (id: string) => (id === req.replace_id ? place.id : id);
      const legs: Pick<RouteMsg, "legs" | "start"> = byRec.get(req.rec_id) ?? fallbackRoute(req.kept_ids);
      const route: RouteMsg = {
        type: "route",
        order: req.kept_ids.map(sw),
        start: legs.start, // 출발점은 그대로
        legs: legs.legs.map((l) => (l.from === req.replace_id || l.to === req.replace_id
          ? { ...l, from: sw(l.from), to: sw(l.to), polyline: null, maps_url: null } : l)), // 바뀐 장소에 닿는 구간만 직선
      };
      remember(req.rec_id, route);
      return {
        rec_id: req.rec_id, replaced_id: req.replace_id, place, route,
        intro: { type: "intro", id: place.id, text: `${place.name_ko}: 목업 소개 문장입니다(실제 서버는 템플릿 문장).`, basis: "template", attribution: null },
      };
    },
  };
}

/** 모르는 rec_id(개발 서버를 다시 띄운 뒤 등): kept_ids로 걷기 10분씩 만든 루트(출발점 없음). */
function fallbackRoute(ids: string[]): Pick<RouteMsg, "legs" | "start"> {
  return {
    start: null,
    legs: ids.slice(1).map((to, i) => ({ from: ids[i], to, mode: "walk", minutes: 10, meters: 800, polyline: null, estimated: true, maps_url: null })),
  };
}
