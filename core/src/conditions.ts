import type { City, ErrorCode } from "./contract";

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

export async function fetchCities(baseUrl: string, opts: { fetch?: typeof fetch } = {}): Promise<City[]> {
  const res = await (opts.fetch ?? fetch)(`${baseUrl.replace(/\/+$/, "")}/api/cities`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as City[];
}

const ERROR_MESSAGES: Record<ErrorCode, string> = {
  RATE_LIMITED: "요청이 너무 잦습니다. 잠시 뒤 다시 시도해 주세요.",
  DAILY_CAP: "오늘 추천 횟수를 다 썼습니다. 내일 다시 시도해 주세요.",
  INVALID_REQUEST: "조건을 다시 확인해 주세요.",
  NOT_ENOUGH_CANDIDATES: "조건에 맞는 장소가 모자랍니다.",
  UPSTREAM_TIMEOUT: "시간이 너무 걸렸습니다. 다시 시도해 주세요.",
  INTERNAL: "서버 오류가 났습니다. 잠시 뒤 다시 시도해 주세요.",
};

export function errorMessage(code: ErrorCode, hint = ""): string {
  return hint && code === "NOT_ENOUGH_CANDIDATES" ? `${ERROR_MESSAGES[code]} ${hint}` : ERROR_MESSAGES[code];
}
