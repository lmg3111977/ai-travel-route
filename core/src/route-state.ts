import type { CapKind, ErrorCode, LatLng, Leg, MustVisitClosed, Place, Relaxed, RouteEvent, StartPoint } from "./contract";
import type { MapRenderer } from "./map-renderer";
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

export interface RouteState {
  phase: "waiting" | "done" | "error";
  recId: string | null;
  stage: StageName | null;
  places: Place[]; // 지금 루트에 있는 장소(route가 오면 방문 순서)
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
}

export function initialRouteState(): RouteState {
  return { phase: "waiting", recId: null, stage: null, places: [], removed: [], legs: [],
    intros: {}, fallback: false, noteUnused: false, relaxed: [], start: null, mustVisitClosed: [], mustVisitUnmatched: [], error: null };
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
      };
    case "error":
      return { ...s, phase: "error", error: { code: e.code, hint: e.hint, cap: e.cap } };
    default:
      return s; // 서버가 먼저 배포돼 모르는 이벤트가 와도 화면을 깨지 않는다
  }
}

/** 지금까지 받은 상태를 지도에 처음부터 다시 그린다(지도가 place 이벤트보다 늦게 준비된 경우). */
export function drawState(r: MapRenderer, s: RouteState, start: LatLng | null, startName?: string): void {
  r.clear();
  s.places.forEach((p) => r.addPlace(p));
  if (s.legs.length) r.showRoute(legPaths(s.legs, s.places, start), s.places.map((p) => p.id), start, startName);
}
