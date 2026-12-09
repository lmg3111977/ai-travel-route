import type { ErrorBody, FeedbackRequest, ReportReason } from "./contract";
import { HttpError } from "./sse-client";

/** L7 장소 신고 사유. 순서·문구는 시안 v2-11 "무엇이 틀렸나요?"(자유 글 칸은 뺌: 자유 글을 받지 않음). */
export const REPORT_REASONS: readonly { value: ReportReason; label: string }[] = [
  { value: "closed", label: "문을 닫았거나 없어졌어요" },
  { value: "location", label: "위치가 달라요" },
  { value: "intro", label: "소개가 틀렸어요" },
  { value: "other", label: "그 밖의 문제" },
];

/** 첫 결과 뒤 의견 묻기 창을 띄우기까지 기다리는 시간[제안]: 결과를 한 번 훑어볼 만큼. */
export const FEEDBACK_PROMPT_DELAY_MS = 4000;
/** 이 탭에서 의견 묻기 창을 이미 띄웠는지(sessionStorage, 탭을 닫으면 사라짐). */
export const FEEDBACK_ASKED_KEY = "ai-travel:feedback-asked";

type GetStore = Pick<Storage, "getItem">;
type SetStore = Pick<Storage, "setItem">;

export function wasFeedbackAsked(storage: GetStore | undefined): boolean {
  try {
    return storage?.getItem(FEEDBACK_ASKED_KEY) === "1";
  } catch {
    return false;
  }
}

export function markFeedbackAsked(storage: SetStore | undefined): void {
  try {
    storage?.setItem(FEEDBACK_ASKED_KEY, "1");
  } catch { /* 저장이 막혀도 이번 화면에서는 메모리 값으로 한 번만 띄운다 */ }
}

/** 별점 제출 뒤 의견 자리에 잠깐 올라왔다 내려가는 문구와 머무는 시간. */
export const THANKS_TEXT = "제출해주셔서 감사합니다!";
export const THANKS_HOLD_MS = 2000;

/** i번째 별(0부터)의 왼쪽 반을 누르면 반 개, 오른쪽 반이면 한 개까지. */
export function starsPicked(i: number, leftHalf: boolean): number {
  return i + (leftHalf ? 0.5 : 1);
}

/** 별점 value일 때 i번째 별의 모양. */
export function starFill(value: number, i: number): "full" | "half" | "empty" {
  return value >= i + 1 ? "full" : value >= i + 0.5 ? "half" : "empty";
}

/** 화살표 키 한 번 = 반 개. 0.5~5 밖으로 나가지 않는다. */
export function stepStars(value: number, dir: 1 | -1): number {
  return Math.min(5, Math.max(0.5, value + dir * 0.5));
}

export function starsLabel(value: number): string {
  return value > 0 ? `5점 중 ${value}점` : "아직 고르지 않음";
}

/** POST /api/feedback. 성공은 204. 거절(4xx·5xx)은 HttpError(본문 = ErrorBody). */
export async function sendFeedback(baseUrl: string, req: FeedbackRequest,
  opts: { fetch?: typeof fetch; signal?: AbortSignal } = {}): Promise<void> {
  const res = await (opts.fetch ?? fetch)(`${baseUrl.replace(/\/+$/, "")}/api/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
    signal: opts.signal,
  });
  if (!res.ok) throw new HttpError(res.status, await res.text());
}

/** 보내기 실패를 한 줄 안내로(무엇이 왜 안 됐고 어떻게 하면 되는지). */
export function feedbackErrorText(e: unknown): string {
  const retry = "보내지 못했어요. 잠시 뒤 다시 보내 주세요.";
  if (!(e instanceof HttpError)) return retry;
  let body: ErrorBody | null = null;
  try { body = JSON.parse(e.body) as ErrorBody; } catch { return retry; }
  if (body?.code === "RATE_LIMITED") return "의견을 너무 자주 보냈어요. 한 시간쯤 뒤에 다시 보내 주세요.";
  if (body?.code === "REC_NOT_FOUND") return "이 추천에는 더 의견을 남길 수 없어요. 새로 추천받은 루트에 남겨 주세요.";
  return retry;
}
