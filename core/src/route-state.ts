import type { CapKind, ErrorCode, LatLng, Leg, MustVisitClosed, Place, Relaxed, RouteEvent, StartPoint } from "./contract";
import type { DayDraw, MapRenderer } from "./map-renderer";
import { dayColor } from "./design-tokens";
import { legPaths } from "./timeline";

export type StageName = Extract<RouteEvent, { type: "stage" }>["name"];
export type Intro = Extract<RouteEvent, { type: "intro" }>;

/** 서버 단계 순서와 화면 문구(피치의 한국어 단계명, 문구는 프론트가 정함). */
// checking(영업 확인)은 D-068부터 서버가 보내지 않는다(계약 값만 남음) → 화면 단계에서 뺀다
export const STAGES: StageName[] = ["filtering", "selecting", "routing", "writing"];
const STAGE_LABELS: Record<StageName, string> = {
  filtering: "조건에 맞는 장소 찾는 중",
  selecting: "AI가 장소 고르는 중",
  checking: "영업 여부 확인 중",
  routing: "동선 짜는 중",
  writing: "소개 쓰는 중",
};
export const stageLabel = (s: StageName) => STAGE_LABELS[s];

/** P5 여러 날: 날마다 route 이벤트 하나가 채우는 값(장소는 state.places의 day로 모은다). */
export interface DayRoute {
  day: number;
  order: string[];
  legs: Leg[];
  start: StartPoint | null;
  region: string | null;
  baseCity: string | null;
  relaxed: Relaxed[]; // 그날 푼 조건(전역 done.relaxed는 모든 날의 합이라 여러 날 안내에 쓰지 않는다)
}

export interface RouteState {
  phase: "waiting" | "done" | "error";
  recId: string | null;
  stage: StageName | null;
  places: Place[]; // 지금 루트에 있는 장소(단일 루트는 route가 오면 방문 순서, 여러 날은 도착 순서 — 날마다 순서는 dayRoutes[].order)
  removed: { id: string; name_ko: string; reason: "closed" }[];
  legs: Leg[];
  intros: Record<string, Intro>;
  fallback: boolean;
  noteUnused: boolean; // R1: 메모를 후보 고르기에 반영하지 못함 → 결과에 짧은 안내
  relaxed: Relaxed[]; // P2: 후보가 모자라 서버가 푼 조건(없으면 빈 목록) → 결과에 완화 안내
  start: StartPoint | null; // P4: 서버가 고른 출발점(route 이벤트). 없으면 출발 줄·핀을 그리지 않는다
  mustVisitClosed: MustVisitClosed[]; // P4: 여행 날짜 요일에 쉬는 꼭 갈 곳(done 이벤트) → 결과 휴무 띠
  mustVisitUnmatched: string[]; // P4: 찾지 못한 꼭 갈 곳(done 이벤트) → 결과 안내 띠
  error: { code: ErrorCode; hint: string; cap?: CapKind | null } | null;
  dayRoutes: DayRoute[]; // P5: 여러 날이면 날짜 순서대로 날마다 하나(단일 루트는 빈 목록)
  daysTotal: number | null; // P5: done.days(route 이벤트 수). 단일 루트는 null
  appliedNoteTags: string[]; // D-080: 입력 문장이 반영된 단서(done 이벤트, 최대 5개) → 결과 머리 아래 배지
}

export function initialRouteState(): RouteState {
  return { phase: "waiting", recId: null, stage: null, places: [], removed: [], legs: [],
    intros: {}, fallback: false, noteUnused: false, relaxed: [], start: null, mustVisitClosed: [], mustVisitUnmatched: [], error: null,
    dayRoutes: [], daysTotal: null, appliedNoteTags: [] };
}

/** SSE 이벤트 → 화면 상태(D-017: Vue·React가 같이 쓰는 순수 함수, 이전 상태를 바꾸지 않음). */
export function reduceRoute(s: RouteState, e: RouteEvent): RouteState {
  switch (e.type) {
    case "accepted":
      return { ...s, recId: e.rec_id };
    case "stage": // STAGES에 없는 단계(D-068 뒤 옛 서버의 checking)는 무시해 단계 표시가 뒤로 가지 않게
      return STAGES.includes(e.name) ? { ...s, stage: e.name } : s;
    case "place":
      return { ...s, places: [...s.places, e] };
    case "place_removed": {
      const gone = s.places.find((p) => p.id === e.id);
      return {
        ...s,
        places: s.places.filter((p) => p.id !== e.id),
        removed: [...s.removed, { id: e.id, name_ko: gone?.name_ko ?? e.id, reason: e.reason }],
      };
    }
    case "route": {
      if (e.day != null) { // P5: 날마다 route 하나 — 날짜별로 따로 두고 도착 순서의 places는 건드리지 않는다
        const dr: DayRoute = { day: e.day, order: e.order, legs: e.legs, start: e.start ?? null,
          region: e.region ?? null, baseCity: e.base_city ?? null, relaxed: e.relaxed ?? [] };
        return { ...s, dayRoutes: [...s.dayRoutes.filter((d) => d.day !== e.day), dr].sort((a, b) => a.day - b.day) };
      }
      const byId = new Map(s.places.map((p) => [p.id, p]));
      const ordered = e.order.map((id) => byId.get(id)).filter((p): p is Place => !!p);
      return { ...s, places: ordered, legs: e.legs, start: e.start ?? null };
    }
    case "intro":
      return { ...s, intros: { ...s.intros, [e.id]: e } };
    case "done":
      return {
        ...s, phase: "done", fallback: e.fallback, noteUnused: e.note_unused ?? false, relaxed: e.relaxed ?? [],
        mustVisitClosed: e.must_visit_closed ?? [], mustVisitUnmatched: e.must_visit_unmatched ?? [],
        daysTotal: e.days ?? null, appliedNoteTags: e.applied_note_tags ?? [],
      };
    case "error":
      return { ...s, phase: "error", error: { code: e.code, hint: e.hint, cap: e.cap } };
    default:
      return s; // 서버가 먼저 배포돼 모르는 이벤트가 와도 화면을 깨지 않는다
  }
}

/** 여러 날 결과의 일수(done.days, 없으면 지금까지 받은 날 수). 단일 루트는 0. */
export const dayCount = (s: RouteState): number => s.daysTotal ?? s.dayRoutes.length;
/** P5: 일수가 둘 이상이면 여러 날 결과. 단일 루트(응답에 day가 없음)는 false라 화면이 지금 그대로 그린다. */
export const isMultiDay = (s: RouteState): boolean => dayCount(s) >= 2;

/** 한 날의 장소(방문 순서). route가 아직 없으면 도착 순서. */
export function dayPlaces(s: RouteState, day: number): Place[] {
  const mine = s.places.filter((p) => p.day === day);
  const order = s.dayRoutes.find((d) => d.day === day)?.order;
  if (!order) return mine;
  const byId = new Map(mine.map((p) => [p.id, p]));
  return order.map((id) => byId.get(id)).filter((p): p is Place => !!p);
}

/** 한 날을 단일 루트 모양의 상태로 본 것: 장소(방문 순서)·구간·출발점·푼 조건만 그날 것이고 나머지는 그대로.
 * 시간표(buildTimeline)·지도(staticOverlay·drawState)가 단일 루트 코드를 그대로 쓰게 한다. */
export function dayView(s: RouteState, day: number): RouteState {
  const r = s.dayRoutes.find((d) => d.day === day);
  return { ...s, places: dayPlaces(s, day), legs: r?.legs ?? [], start: r?.start ?? null, relaxed: r?.relaxed ?? [] };
}

/** P5 [전체] 탭: 모든 날을 날짜별 색으로 한 지도에 다시 그린다. */
export function drawAll(r: MapRenderer, s: RouteState, corrected?: (leg: Leg, day: number) => boolean): void {
  r.clear();
  const days: DayDraw[] = Array.from({ length: dayCount(s) }, (_, i) => {
    const v = dayView(s, i + 1);
    const start = v.start ? { lat: v.start.lat, lng: v.start.lng } : null;
    return { day: i + 1, color: dayColor(i + 1), places: v.places, paths: legPaths(v.legs, v.places, start, corrected && ((l) => corrected(l, i + 1))), start, startName: v.start?.name_ko };
  });
  r.showAll(days);
}

/** 지금까지 받은 상태를 지도에 처음부터 다시 그린다(지도가 place 이벤트보다 늦게 준비된 경우). */
export function drawState(r: MapRenderer, s: RouteState, start: LatLng | null, startName?: string, corrected?: (leg: Leg) => boolean): void {
  r.clear();
  s.places.forEach((p) => r.addPlace(p));
  if (s.legs.length) r.showRoute(legPaths(s.legs, s.places, start, corrected), s.places.map((p) => p.id), start, startName);
}
