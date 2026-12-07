import type { City } from "./contract";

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

/** R3 자유 입력 최대 글자 수(서버 contract.py NOTE_MAX와 같게). */
export const NOTE_MAX = 80;

export async function fetchCities(baseUrl: string, opts: { fetch?: typeof fetch } = {}): Promise<City[]> {
  const res = await (opts.fetch ?? fetch)(`${baseUrl.replace(/\/+$/, "")}/api/cities`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as City[];
}
