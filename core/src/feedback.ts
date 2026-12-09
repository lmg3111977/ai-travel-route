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
