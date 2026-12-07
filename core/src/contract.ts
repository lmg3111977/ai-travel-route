// backend/app/contract.py를 손으로 옮긴 타입. 정본은 contract.py(바꾸면 여기도 같이). 자동 생성은 `~`.

export type Theme = "sight" | "food" | "cafe";
export type Badge = "community_pick" | "lesser_known";

export interface RouteRequest {
  city?: "osaka";
  trip_date?: string; // YYYY-MM-DD(JST), 생략하면 내일
  duration: "half" | "full";
  start_time?: string; // HH:MM, 기본 10:00
  start_point: "namba" | "umeda";
  budget: "low" | "mid" | "high";
  companion: "solo" | "friends" | "couple" | "family";
  themes: Theme[];
  lesser_known: "low" | "mid" | "high";
  seed?: number | null; // 0 이상 2^31 미만 정수(rec_log.seed int4)
  turnstile_token?: string | null;
}

export interface LatLng {
  lat: number;
  lng: number;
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
  | "NOT_ENOUGH_CANDIDATES" | "UPSTREAM_TIMEOUT" | "INTERNAL";

export interface Place {
  type: "place";
  id: string;
  name_ko: string;
  name_local: string;
  theme: Theme;
  lat: number;
  lng: number;
  badges: Badge[];
  stay_min: number;
  price_band: number | null;
  closed_unknown: boolean;
  google_place_id: string | null;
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
  | { type: "place_removed"; id: string; reason: "closed" | "time" }
  | { type: "route"; order: string[]; legs: Leg[]; timeline: { id: string; arrive: string; depart: string }[] }
  | {
      type: "intro"; id: string; text: string; basis: "wikivoyage" | "template";
      attribution: { url: string; license: string; modified: boolean } | null;
    }
  | { type: "done"; rec_id: string; fallback: boolean }
  | { type: "error"; code: ErrorCode; hint: string; cap?: CapKind | null };
