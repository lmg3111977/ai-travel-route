import type { ErrorCode, RouteRequest, Theme } from "./contract";

/** 오류·거절 안내 화면(S5). limit = 한도 초과(429), bot = Turnstile 실패(403), relax = 조건 완화 제안, retry = 다시 시도. */
export interface Notice {
  kind: "limit" | "bot" | "relax" | "retry" | "invalid";
  title: string;
  detail: string;
}

const NOTICES: Record<ErrorCode, Notice> = {
  RATE_LIMITED: { kind: "limit", title: "잠깐 쉬었다 가요", detail: "요청이 너무 잦습니다. 한 시간쯤 뒤에 다시 시도해 주세요." },
  DAILY_CAP: { kind: "limit", title: "오늘 준비한 추천을 모두 썼어요", detail: "내일(한국 시간 자정 이후) 다시 시도해 주세요." },
  BOT_CHECK_FAILED: { kind: "bot", title: "사람인지 확인하지 못했어요", detail: "확인 상자를 다시 체크한 뒤 시도해 주세요." },
  INVALID_REQUEST: { kind: "invalid", title: "조건을 다시 확인해 주세요", detail: "" },
  NOT_ENOUGH_CANDIDATES: { kind: "relax", title: "조건에 맞는 장소가 모자라요", detail: "아래처럼 조건을 조금 넓혀 보세요." },
  UPSTREAM_TIMEOUT: { kind: "retry", title: "시간이 너무 걸렸어요", detail: "잠시 뒤 다시 시도해 주세요." },
  INTERNAL: { kind: "retry", title: "서버 오류가 났어요", detail: "잠시 뒤 다시 시도해 주세요." },
};

/** 서버 hint가 있으면 설명으로 쓴다. 같은 DAILY_CAP이라도 구글 카운터(hint에 "지도")는 제목을 바꾼다. */
export function errorNotice(code: ErrorCode, hint = ""): Notice {
  const base = NOTICES[code];
  if (code === "DAILY_CAP" && hint.includes("지도")) {
    return { kind: "limit", title: "지도 서비스 사용량이 오늘은 다 찼어요", detail: hint };
  }
  if (code === "NOT_ENOUGH_CANDIDATES") return { ...base, detail: hint ? `${hint}. ${base.detail}` : base.detail };
  return { ...base, detail: hint || base.detail };
}

export type RelaxForm = Pick<Required<RouteRequest>, "duration" | "budget" | "themes" | "lesser_known">;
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
  if (f.duration === "half") out.push({ label: "하루 일정으로(더 넓은 범위에서 찾기)", patch: { duration: "full" } });
  return out;
}
