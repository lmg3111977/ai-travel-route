// backend/app/contract.py를 손으로 옮긴 타입. 정본은 contract.py(바꾸면 여기도 같이). 자동 생성은 `~`.

export type Theme = "sight" | "food" | "cafe";
export type Badge = "community_pick" | "lesser_known";
export type Companion = "solo" | "friends" | "couple" | "family";
export type BaseCity = "auto" | "osaka";
export type Range = "near" | "city" | "far";
/** done.relaxed: 후보가 모자라 서버가 푼 조건(푼 순서). radius = 범위를 넓힘 · leg_cap = 한 번 이동 상한을 늘림 · count = 장소 수를 줄임 */
export type Relaxed = "radius" | "leg_cap" | "count";

/** P5(D-073): 여러 날 일수 범위·하루 장소 상한·본 장소 상한(서버 contract.py DAYS_MIN·DAYS_MAX·DAY_PLACES_MAX·EXCLUDE_MAX와 같게). */
export const DAYS_MIN = 2;
export const DAYS_MAX = 7;
export const DAY_PLACES_MAX = 7;
export const EXCLUDE_MAX = 40;

export interface RouteRequest {
  city?: "osaka";
  trip_date?: string; // YYYY-MM-DD(JST), 생략하면 내일
  duration: "half" | "full" | "multi"; // P5: multi = 여러 날(days 필수, 날마다 하루 기준)
  budget: "low" | "mid" | "high";
  // 메인페이지(D-055·D-062): 동행을 고르지 않았으면 null로 보낸다(입력 문장 유무와 관계없이). 비면 서버가 프롬프트 조건에서 뺀다
  companion?: Companion | null;
  themes: Theme[];
  lesser_known: "low" | "mid" | "high";
  seed?: number | null; // 0 이상 2^31 미만 정수(rec_log.seed int4)
  turnstile_token?: string | null;
  exclude_ids?: string[]; // R2a 이미 본 장소(pl_ 형식, 최대 40개). 브라우저 sessionStorage에만 둔다(D-018)
  // P2(D-071·D-073): 기본값 그대로면 P2 전과 같은 결과. 조건 화면은 요청 본문에 세 값을 늘 넣는다(conditions.ts)
  base_city?: BaseCity; // 기준 도시(auto = 서버가 고름)
  range?: Range; // 이동 범위: 한 동네 위주 · 시내 곳곳 · 멀어도 괜찮아요
  less_walking?: boolean; // 걷기 적게
  // P4(D-065): 꼭 갈 곳(우리 장소 id, 장소 검색으로 고름, 최대 MUST_VISIT_MAX = 3). 출발점은 서버가 고른다(route.start)
  must_visit?: string[];
  note?: string | null; // R3 자유 입력 1줄(선호). 서버가 제어문자는 공백으로, URL은 지우고 정리 후 80자(NOTE_MAX) 초과면 422, 비면 null
  // P5(D-073): 일수는 duration "multi"일 때만(2~7). half·full이면 키 자체를 보내지 않는다(서버가 422). regions는 지금 지원 묶음이 하나뿐이라 보내지 않는다
  days?: number;
  regions?: string[];
  // D-081(2-JS안): 앱 지도에서 고른 우리 DB 밖 꼭 갈 곳. must_visit과 합쳐 최대 3곳. 고른 곳이 있을 때만 키를 넣는다
  custom_must_visit?: CustomMustVisit[];
}

/** D-081: 지도에서 고른 곳(이름은 구글 이름 그대로, 그 요청과 화면 메모리에만 — D-083). google_place_id는 영구 보관 허용 값. */
export interface CustomMustVisit {
  name: string;
  lat: number;
  lng: number;
  google_place_id?: string;
}
/** D-081 바꾸기: 루트에 남은 pl_custom_*(추천 응답 id)의 이름·좌표를 화면이 다시 보낸다. */
export interface CustomPlaceRef extends CustomMustVisit {
  id: string;
}

export interface LatLng {
  lat: number;
  lng: number;
}

/** P4: 서버가 고른 출발점(구간 "start"의 위치). code = 지명 코드(예: namba·umeda·shinsaibashi) */
export interface StartPoint {
  code: string;
  name_ko: string;
  lat: number;
  lng: number;
}

/** P4 done.must_visit_closed 항목: 여행 날짜 요일에 쉬는 꼭 갈 곳(루트에는 그대로 있음). weekday = ISO 1=월~7=일 */
export interface MustVisitClosed {
  id: string;
  name_ko: string;
  weekday: number;
  day?: number; // P5: 그 장소를 넣은 날(1부터). 단일 루트에서는 없음
}

/** P4 GET /api/places/search 항목(꼭 갈 곳 고르기) */
export interface PlaceSearchItem {
  id: string;
  name_ko: string;
  name_local: string;
  theme: Theme;
  area: string | null;
}

/** GET /api/cities 항목 */
export interface City {
  code: string;
  name_ko: string;
  bbox: { min_lat: number; max_lat: number; min_lng: number; max_lng: number };
  start_points: Record<string, LatLng>; // namba·umeda
}

/** 스트림을 열기 전 거절(403·422·429)의 본문. 스트림 안의 error 이벤트와 모양이 같다. */
export interface ErrorBody {
  type: "error";
  code: ErrorCode;
  hint: string;
  cap?: CapKind | null;
}

/** DAILY_CAP일 때만: service = 서비스 일일 추천 상한(JST 자정), google = 구글 호출 카운터(LA 자정). 없으면 예전 서버. */
export type CapKind = "service" | "google";

export type ErrorCode =
  | "RATE_LIMITED" | "DAILY_CAP" | "BOT_CHECK_FAILED" | "INVALID_REQUEST"
  | "NOT_ENOUGH_CANDIDATES" | "UPSTREAM_TIMEOUT" | "INTERNAL"
  | "REC_NOT_FOUND"; // R2b 바꾸기 404(rec이 없거나 24시간 지남)

export interface Place {
  type: "place";
  id: string;
  name_ko: string;
  name_local: string;
  theme: Theme;
  lat: number;
  lng: number;
  badges: Badge[];
  price_band: number | null;
  closed_unknown: boolean;
  google_place_id: string | null;
  day?: number; // P5: 몇째 날 루트의 장소(1부터). 단일 루트에서는 없음
}

export interface Leg {
  from: string;
  to: string;
  mode: "walk" | "transit_est";
  minutes: number;
  meters: number;
  polyline: string | null;
  estimated: boolean;
  maps_url: string | null;
}

export type RouteEvent =
  | { type: "accepted"; rec_id: string }
  | { type: "stage"; name: "filtering" | "selecting" | "checking" | "routing" | "writing" }
  | Place
  | { type: "place_removed"; id: string; reason: "closed" }
  // P1c(D-071 ⑩): 시각 없는 순서표 — 도착·출발 시각(timeline)·체류(stay_min)·출발 시각(start_time)은 계약에서 빠짐
  // P5 여러 날: 날마다 route 하나. day = 몇째 날 · region = 그날 묶음 · base_city = 그날 기준 도시 코드 · relaxed = 그날 푼 조건. 단일 루트에서는 모두 없음
  | {
      type: "route"; order: string[]; legs: Leg[]; start?: StartPoint | null;
      day?: number; region?: string; base_city?: string; relaxed?: Relaxed[];
    }
  | {
      type: "intro"; id: string; text: string; basis: "wikivoyage" | "template";
      attribution: { url: string; license: string; modified: boolean } | null; day?: number;
    }
  // note_unused(R1, D-058): 메모가 있었지만 후보 고르기에 쓰지 못함. 예전 서버는 보내지 않는다
  // must_visit_closed·must_visit_unmatched(P4): 꼭 갈 곳 안내(없으면 빈 목록, 예전 서버는 보내지 않는다)
  | {
      type: "done"; rec_id: string; fallback: boolean; note_unused?: boolean; relaxed?: Relaxed[];
      must_visit_closed?: MustVisitClosed[]; must_visit_unmatched?: string[];
      days?: number; // P5: 여러 날 결과의 일수(route 이벤트 수). 단일 루트에서는 없음
      applied_note_tags?: string[]; // D-080: 입력 문장이 반영된 단서의 짧은 표시(최대 5개, 없으면 빈 목록, 예전 서버는 보내지 않는다)
    }
  | { type: "error"; code: ErrorCode; hint: string; cap?: CapKind | null };

/** R2b POST /api/routes/replace 요청. kept_ids = 지금 루트 순서의 id(replace_id 포함). */
export interface ReplaceRequest {
  rec_id: string;
  replace_id: string;
  kept_ids: string[];
  exclude_ids: string[];
  day?: number; // P5: 바꿀 날(1~7). 여러 날 rec이면 필수, 단일 rec이면 보내지 않는다. kept_ids는 그날 장소만
  custom_places?: CustomPlaceRef[]; // D-081: kept_ids에 pl_custom_*가 있으면 빠짐없이(없으면 서버 422). 없으면 키를 보내지 않는다
}

/** L7 신고 사유: 문 닫음·없어짐 / 위치가 다름 / 소개가 틀림 / 그 밖. */
export type ReportReason = "closed" | "location" | "intro" | "other";

/** L7 POST /api/feedback(성공 204, 본문 없음). 별점(stars 0.5~5, 반 개 단위)은 rec마다 하나(첫 값 유지, 다시 보내도 204),
 * 신고는 place_id·reason이 꼭 있음.
 * 글(note)은 reason "other" 신고에만(서버가 정리한 뒤 300자까지). 그 밖의 필드는 서버가 422로 거절한다.
 * 오류는 ErrorBody(404 REC_NOT_FOUND·422·429 RATE_LIMITED·503). */
export type FeedbackRequest =
  | { rec_id: string; kind: "rating"; stars: number }
  | { rec_id: string; kind: "report"; place_id: string; reason: ReportReason; note?: string }
  | { rec_id: string; kind: "comment"; note: string };

/** 바꾼 장소 + 소개(템플릿) + 다시 계산한 루트 전체. 오류는 ErrorBody(404·409·422·429). */
export interface ReplaceResponse {
  rec_id: string;
  replaced_id: string;
  place: Place;
  intro: Extract<RouteEvent, { type: "intro" }>;
  route: Extract<RouteEvent, { type: "route" }>;
}
