import type { BaseCity, City, Range, RouteRequest } from "./contract";

/** 조건 화면이 들고 있는 값(요청에서 seed·토큰·본 장소를 뺀 것). companion null = 고르지 않음, 그대로 null로 보냄(D-062). */
export type ConditionValues = Required<Omit<RouteRequest, "seed" | "turnstile_token" | "exclude_ids">>;

/** 이동 범위 단계: [값, 이름, 설명](메인.md 3절 문구). 요약·완화 안내도 이 이름을 쓴다. */
export const RANGE_STEPS: [Range, string, string][] = [
  ["near", "한 동네 위주", "한 동네 안 가까운 곳 위주로 다녀요."],
  ["city", "시내 곳곳", "도시 안 여기저기를 오가요."],
  ["far", "멀어도 괜찮아요", "이동이 길어져도 더 넓게 찾아요."],
];
export const rangeName = (r: Range) => RANGE_STEPS.find(([v]) => v === r)?.[1] ?? "";

/** 접힌 이동 범위 줄: 단계 이름(+ " · 걷기 적게"). 둘 다 기본(시내 곳곳·끔)일 때만 dflt(= "· 기본" 표시). */
export function rangeRowText(f: Pick<ConditionValues, "range" | "less_walking">): { text: string; dflt: boolean } {
  return { text: rangeSummary(f), dflt: f.range === "city" && !f.less_walking };
}
/** 결과 조건 요약 끝에 붙는 말: "{단계 이름}"(+ " · 걷기 적게") */
export const rangeSummary = (f: Pick<ConditionValues, "range" | "less_walking">) =>
  rangeName(f.range) + (f.less_walking ? " · 걷기 적게" : "");
/** 접힌 기준 도시 줄: 자동(기본) 또는 오사카 */
export const baseCityRowText = (b: BaseCity): { text: string; dflt: boolean } =>
  b === "auto" ? { text: "자동", dflt: true } : { text: "오사카", dflt: false };

/** 조건 화면의 처음 값(도시 오사카·내일·하루·난바, 이동 범위 시내 곳곳·걷기 적게 끔·기준 도시 자동). */
export function defaultConditions(now = new Date()): ConditionValues {
  return {
    city: "osaka", trip_date: defaultTripDate(now), duration: "full", start_point: "namba",
    budget: "mid", companion: null, themes: ["sight", "food"], lesser_known: "mid", note: "",
    base_city: "auto", range: "city", less_walking: false,
  };
}

/** 요청 본문: 조건 값 전부(이동 범위 세 값 포함, 늘 들어간다) + seed·토큰·본 장소. */
export function buildRouteRequest(f: ConditionValues, extra: Pick<RouteRequest, "seed" | "turnstile_token" | "exclude_ids">): RouteRequest {
  return { ...f, themes: [...f.themes], ...extra };
}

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
