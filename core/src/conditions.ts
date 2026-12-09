import type { City, Companion, RouteRequest } from "./contract";

/** 조건 화면이 들고 있는 값(요청에서 seed·토큰·본 장소를 뺀 것). companion null = 아직 고르지 않음(companionFor). */
export type ConditionValues = Required<Omit<RouteRequest, "seed" | "turnstile_token" | "exclude_ids">>;

const JST_OFFSET_MS = 9 * 60 * 60 * 1000; // 일본은 서머타임이 없다
const DAY_MS = 24 * 60 * 60 * 1000;

function jstDate(now: Date, plusDays: number): string {
  return new Date(now.getTime() + JST_OFFSET_MS + plusDays * DAY_MS).toISOString().slice(0, 10);
}

/** 여행 날짜 기본값 = JST 내일(D-028). */
export const defaultTripDate = (now = new Date()) => jstDate(now, 1);
/** 서버가 받는 마지막 날 = JST 오늘 + 90일. */
export const maxTripDate = (now = new Date()) => jstDate(now, 90);
export const minTripDate = (now = new Date()) => jstDate(now, 0);

/** 출발 시각 상한(D-043, 서버 contract.py START_TIME_LATEST와 같게): 일정이 자정을 넘지 않게. */
const START_TIME_LATEST = { full: "14:00", half: "18:00" } as const;
export const latestStartTime = (duration: "half" | "full") => START_TIME_LATEST[duration];
/** HH:MM은 문자열 비교로 시각 순서가 맞다. */
export const clampStartTime = (time: string, duration: "half" | "full") =>
  time > latestStartTime(duration) ? latestStartTime(duration) : time;

/** 동행 충돌(D-055, 메인페이지 구현): 입력 문장이 있고 동행을 고르지 않았으면(null) 비워 보낸다(서버가 문장의 선호를 따름).
 * 직접 고른 동행은 그대로, 문장이 없으면 예전 기본값 혼자. */
export function companionFor(note: string | null | undefined, chosen: Companion | null): Companion | undefined {
  return chosen ?? (note?.trim() ? undefined : "solo");
}

const WEEKDAY_KO = "일월화수목금토";
/** YYYY-MM-DD에 n일을 더한다(달력 계산만, 시간대 무관). */
export function addDays(ymd: string, n: number): string {
  const [y, m, d] = ymd.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}

/** "2026-12-10" → "12월 10일 (목)"(조건 줄·결과 조건 요약). */
export function formatTripDate(ymd: string): string {
  const [y, m, d] = ymd.split("-").map(Number);
  return `${m}월 ${d}일 (${WEEKDAY_KO[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]})`;
}

/** R3 자유 입력 최대 글자 수(서버 contract.py NOTE_MAX와 같게). */
export const NOTE_MAX = 80;

export async function fetchCities(baseUrl: string, opts: { fetch?: typeof fetch } = {}): Promise<City[]> {
  const res = await (opts.fetch ?? fetch)(`${baseUrl.replace(/\/+$/, "")}/api/cities`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as City[];
}
