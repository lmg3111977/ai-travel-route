// 목업 사이트의 가짜 API(순수 함수). 응답은 로컬 가짜 백엔드에서 녹화한 recordings.json(mock/record.mjs)을 돌려 쓴다.
// 한도·Turnstile·Claude·구글을 거치지 않으니 몇 번이든 같은 모양의 결과가 나온다. 개발 서버(npm run mock)에서만 쓰인다.
import type { City, Leg, Place, PlaceSearchItem, ReplaceRequest, ReplaceResponse, RouteEvent, RouteRequest } from "@ai-travel/core";
import recordings from "./recordings.json" with { type: "json" };

type Recording = { duration: string; events: RouteEvent[] };
type RouteMsg = Extract<RouteEvent, { type: "route" }>;

/** D-080: 입력 문장(note)이 있으면 반영된 단서 예시를, 없으면 빈 목록을 돌려 준다(목업은 실제 해석을 하지 않는다). */
const mockNoteTags = (note?: string | null): string[] => (note?.trim() ? ["걷기 적게", "카페 포함"] : []);

export function createMockApi() {
  const routes = recordings.routes as Recording[];
  const pool = new Map<string, Place>();
  for (const r of routes) for (const e of r.events) if (e.type === "place") pool.set(e.id, e);
  const turn = new Map<string, number>(); // 조건마다 다음에 줄 녹화본 번호
  const byRec = new Map<string, RouteMsg>(); // rec_id → 지금 루트(바꾸기를 여러 번 해도 구간이 이어지게, 최근 200개)
  const multiByRec = new Map<string, Map<number, RouteMsg>>(); // P5: rec_id → 날짜별 지금 루트(바꾸기용)
  let seq = 0;
  let pick = 0;
  const remember = (rec_id: string, m: RouteMsg) => {
    byRec.set(rec_id, m);
    if (byRec.size > 200) byRec.delete(byRec.keys().next().value!);
  };

  /** P5 여러 날 목업: 녹화본에 없는 모양이라 장소 풀에서 날마다 나눠 만든다(날짜 사이 중복 없음).
   * 1일차 출발은 녹화본 그대로·2일차는 조건을 푼 날(relaxed)·3일차부터는 출발점 없음, 2일차 첫 장소는 그날 요일에 쉬는 꼭 갈 곳으로 알린다. */
  function multiEvents(days: number, tripDate?: string, note?: string | null): RouteEvent[] {
    const rec_id = `mock-${++seq}`;
    const ids = [...pool.keys()];
    const per = Math.max(2, Math.min(5, Math.floor(ids.length / days)));
    const start = routes.flatMap((r) => r.events).find((e): e is RouteMsg => e.type === "route")?.start ?? null;
    const events: RouteEvent[] = [{ type: "accepted", rec_id }, { type: "stage", name: "filtering" }, { type: "stage", name: "selecting" }];
    const msgs = new Map<number, RouteMsg>();
    const closed: { id: string; name_ko: string; weekday: number; day: number }[] = [];
    for (let d = 1; d <= days; d++) {
      const mine = ids.slice((d - 1) * per, d * per).map((id) => pool.get(id)!);
      mine.forEach((p) => events.push({ ...p, day: d }));
      const order = mine.map((p) => p.id);
      const legs: Leg[] = order.map((to, i) => ({ from: i ? order[i - 1] : "start", to, mode: "walk", minutes: 8 + i, meters: 600 + 100 * i, polyline: null, estimated: true, maps_url: null }));
      const st = d === 1 ? start : null;
      const msg: RouteMsg = { type: "route", day: d, order, legs: st ? legs : legs.slice(1), start: st, region: "kansai", base_city: "osaka", ...(d === 2 ? { relaxed: ["radius" as const] } : {}) };
      msgs.set(d, msg);
      events.push({ type: "stage", name: "routing" }, msg);
      mine.forEach((p) => events.push({ type: "intro", id: p.id, text: `${p.name_ko}: 목업 소개 문장입니다.`, basis: "template", attribution: null, day: d }));
      if (d === 2 && tripDate) closed.push({ id: mine[0].id, name_ko: mine[0].name_ko, weekday: ((new Date(`${tripDate}T00:00:00Z`).getUTCDay() + 1 + 6) % 7) + 1, day: 2 }); // 2일차 = trip_date + 1일
    }
    // 첫 장소가 시작 구간이 없는 날(출발점 없음)은 첫 구간을 뺐으므로 그대로 둔다
    events.push({ type: "done", rec_id, fallback: false, note_unused: false, relaxed: ["radius"], must_visit_closed: closed, must_visit_unmatched: [], days, applied_note_tags: mockNoteTags(note) });
    multiByRec.set(rec_id, msgs);
    return events;
  }

  /** P5 날짜별 바꾸기: 그날 후보가 아닌 풀의 다른 장소로(다른 날·kept·본 장소와 안 겹치게), 그날 구간만 새로. */
  function replaceDay(req: ReplaceRequest): ReplaceResponse {
    const days = multiByRec.get(req.rec_id)!;
    const day = req.day!;
    const used = new Set([...days.values()].flatMap((m) => m.order));
    const avoid = new Set([...used, ...req.exclude_ids]);
    const free = [...pool.values()].filter((p) => !avoid.has(p.id));
    const place = { ...(free.length ? free[pick++ % free.length] : [...pool.values()].find((p) => !req.kept_ids.includes(p.id))!), day };
    const prev = days.get(day)!;
    const sw = (id: string) => (id === req.replace_id ? place.id : id);
    const route: RouteMsg = { ...prev, order: req.kept_ids.map(sw),
      legs: prev.legs.map((l) => (l.from === req.replace_id || l.to === req.replace_id ? { ...l, from: sw(l.from), to: sw(l.to), polyline: null, maps_url: null } : l)) };
    days.set(day, route);
    return { rec_id: req.rec_id, replaced_id: req.replace_id, place, route,
      intro: { type: "intro", id: place.id, text: `${place.name_ko}: 목업 소개 문장입니다(실제 서버는 템플릿 문장).`, basis: "template", attribution: null, day } };
  }

  return {
    cities: () => recordings.cities as City[],

    /** 조건(일정 길이)에 맞는 녹화본을 차례로 돌려 준다(출발점은 녹화본이 가진 서버 선택 start). rec_id는 요청마다 새로.
     * must_visit은 목업에서 쓰지 않는다(녹화본 그대로). */
    routeEvents(req: Pick<RouteRequest, "duration"> & Partial<Pick<RouteRequest, "must_visit" | "days" | "trip_date" | "note">>): RouteEvent[] {
      if (req.duration === "multi") return multiEvents(req.days ?? 3, req.trip_date, req.note);
      const key = req.duration;
      const same = routes.filter((r) => r.duration === key);
      const list = same.length ? same : routes;
      const n = turn.get(key) ?? 0;
      turn.set(key, n + 1);
      const rec_id = `mock-${++seq}`;
      const events = list[n % list.length].events.map((e) => (e.type === "done" ? { ...e, rec_id, applied_note_tags: mockNoteTags(req.note) } : "rec_id" in e ? { ...e, rec_id } : e));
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
      if (req.day != null && multiByRec.has(req.rec_id)) return replaceDay(req);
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
