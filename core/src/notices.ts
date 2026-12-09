import { clampStartTime } from "./conditions";
import type { CapKind, ErrorCode, RouteRequest, Theme } from "./contract";

/** 오류·거절 안내 화면(S5). limit = 한도 초과(429), bot = Turnstile 실패(403), relax = 조건 완화 제안, retry = 다시 시도. */
export interface Notice {
  kind: "limit" | "bot" | "relax" | "retry" | "invalid";
  title: string;
  detail: string;
}

const NOTICES: Record<ErrorCode, Notice> = {
  RATE_LIMITED: { kind: "limit", title: "잠깐 사이에 루트를 너무 많이 만들었어요", detail: "한 시간쯤 뒤에 다시 시도해 주세요." },
  DAILY_CAP: { kind: "limit", title: "오늘 준비한 추천을 모두 썼어요", detail: "내일(한국 시간 자정 이후) 다시 시도해 주세요." },
  BOT_CHECK_FAILED: { kind: "bot", title: "사람인지 확인하지 못했어요", detail: "[조건 바꾸기]로 돌아가 [루트 만들기]를 다시 눌러 주세요. 확인 상자가 보이면 체크해 주세요." },
  INVALID_REQUEST: { kind: "invalid", title: "조건을 다시 확인해 주세요", detail: "" },
  NOT_ENOUGH_CANDIDATES: { kind: "relax", title: "조건에 맞는 장소가 모자라요", detail: "아래처럼 조건을 조금 넓혀 보세요." },
  UPSTREAM_TIMEOUT: { kind: "retry", title: "시간이 너무 걸렸어요", detail: "잠시 뒤 다시 시도해 주세요." },
  INTERNAL: { kind: "retry", title: "서버 오류가 났어요", detail: "잠시 뒤 다시 시도해 주세요." },
  REC_NOT_FOUND: { kind: "retry", title: "이 추천은 더 바꿀 수 없어요", detail: "[다시 추천]으로 새 추천을 받아 주세요." },
};

/** 구글 카운터(LA 자정 초기화) 한도의 본문. 서버 GOOGLE_CAP_HINT와 같은 시각을 해요체로(감사 A20·A21). */
export const GOOGLE_CAP_DETAIL = "한국 시간 오후 4~5시(미국 서부 자정)에 다시 쓸 수 있어요.";
/** 서버 hint가 늘 같은 고정 문장인 한도·사람 확인은 화면 문구(해요체, 문구_용어집 T6)를 쓰고 hint는 버린다(감사 A20).
 * 그 밖에는 hint가 있으면 설명으로 쓴다(후보 부족 이유·입력 문제 칸 이름). */
const FIXED_TEXT: ErrorCode[] = ["RATE_LIMITED", "BOT_CHECK_FAILED", "DAILY_CAP"];

/** 같은 DAILY_CAP이라도 구글 카운터(cap = "google")는 제목을 바꾼다.
 * cap이 없는 예전 서버 응답만 hint 문구("지도")로 구분한다. 모르는 code는 INTERNAL(다시 시도)로 보여 준다. */
export function errorNotice(code: ErrorCode, hint = "", cap?: CapKind | null): Notice {
  const base = NOTICES[code] ?? NOTICES.INTERNAL;
  const google = cap ? cap === "google" : hint.includes("지도");
  if (code === "DAILY_CAP" && google) {
    return { kind: "limit", title: "지도 서비스 사용량이 오늘은 다 찼어요", detail: GOOGLE_CAP_DETAIL };
  }
  if (code === "NOT_ENOUGH_CANDIDATES") return { ...base, detail: hint ? `${hint}. ${base.detail}` : base.detail };
  if (FIXED_TEXT.includes(code)) return base;
  return { ...base, detail: hint || base.detail };
}

export type RelaxForm = Pick<Required<RouteRequest>, "duration" | "start_time" | "budget" | "themes" | "lesser_known">;
export interface RelaxSuggestion {
  label: string;
  patch: Partial<RelaxForm>;
}

const THEME_ORDER: Theme[] = ["sight", "food", "cafe"];
const THEME_KO: Record<Theme, string> = { sight: "관광지", food: "맛집", cafe: "카페" };

/** 후보 부족일 때 조건을 한 가지씩 넓히는 제안(4_설계 화면 흐름 "실패 안내"). 이미 가장 넓으면 빈 목록. */
export function relaxSuggestions(f: RelaxForm): RelaxSuggestion[] {
  const out: RelaxSuggestion[] = [];
  const missing = THEME_ORDER.find((t) => !f.themes.includes(t));
  if (missing) out.push({ label: `테마에 '${THEME_KO[missing]}' 더하기`, patch: { themes: [...f.themes, missing] } });
  if (f.lesser_known !== "low") {
    out.push({ label: "덜 알려진 곳 비율 낮추기", patch: { lesser_known: f.lesser_known === "high" ? "mid" : "low" } });
  }
  if (f.budget !== "high") out.push({ label: "예산 넉넉히", patch: { budget: f.budget === "low" ? "mid" : "high" } });
  // 하루 일정은 출발 시각 상한이 더 이르다(D-043): 바로 제출할 수 있게 같이 맞춘다
  if (f.duration === "half") {
    out.push({ label: "하루 일정으로(더 넓은 범위에서 찾기)", patch: { duration: "full", start_time: clampStartTime(f.start_time, "full") } });
  }
  return out;
}

const NO_RELAX_DETAIL = "조건을 더 넓힐 수 없어요. 출발 지점이나 날짜를 바꿔 다시 시도해 주세요.";

/** 안내 상자에 그릴 내용: 문구 + (후보 부족이면) 조건 완화 버튼. 넓힐 조건이 없으면 "아래처럼" 대신 다른 안내. */
export function noticeFor(err: { code: ErrorCode; hint: string; cap?: CapKind | null }, form: RelaxForm):
  { notice: Notice; suggestions: RelaxSuggestion[] } {
  const notice = errorNotice(err.code, err.hint, err.cap);
  if (notice.kind !== "relax") return { notice, suggestions: [] };
  const suggestions = relaxSuggestions(form);
  if (suggestions.length) return { notice, suggestions };
  return { notice: { ...notice, detail: err.hint ? `${err.hint}. ${NO_RELAX_DETAIL}` : NO_RELAX_DETAIL }, suggestions };
}

/** L2: 예상 못 한 오류(Vue 오류 처리기·처리 안 된 Promise·이 사이트 스크립트 오류) 때 화면 위에 띄우는 안내. */
export const CRASH_NOTICE = "문제가 생겼습니다. 새로고침해 주세요.";

/** window "error" 이벤트가 이 사이트 스크립트에서 났는지. 다른 출처(구글 지도·Turnstile 등) 스크립트 오류와
 * 출처를 숨긴 "Script error."는 안내를 띄우지 않는다(그 기능은 자체 오류 표시가 있다). */
export function isOwnScriptError(ev: { message?: string; filename?: string }, origin: string): boolean {
  if (!ev.filename) return !!ev.message && ev.message !== "Script error.";
  return ev.filename.startsWith(`${origin}/`);
}

/** 처리 안 된 Promise 거절이 이 사이트 코드에서 났는지(스택에 이 출처가 있음). 구글 지도·Turnstile 같은
 * 다른 출처 스크립트의 내부 거절은 안내를 띄우지 않는다. 스택 없는 값(Error가 아님)도 띄우지 않는다. */
export function isOwnRejection(reason: unknown, origin: string): boolean {
  return reason instanceof Error && typeof reason.stack === "string" && reason.stack.includes(`${origin}/`);
}
