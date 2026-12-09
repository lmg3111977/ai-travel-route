import { describe, expect, it } from "vitest";
import {
  FEEDBACK_ASKED_KEY, COMMENT_NOTE_MAX, COMMENT_STARS_MAX, REPORT_NOTE_MAX, REPORT_REASONS, commentRequest, THANKS_HOLD_MS, reportRequest, THANKS_TEXT, feedbackErrorText, markFeedbackAsked, sendFeedback,
  starFill, starsLabel, starsPicked, stepStars, wasFeedbackAsked,
} from "../src/feedback";
import { HttpError } from "../src/sse-client";

const err = (status: number, code: string) => new HttpError(status, JSON.stringify({ type: "error", code, hint: "x" }));

describe("sendFeedback (L7 POST /api/feedback)", () => {
  it("posts the request as JSON to /api/feedback and resolves on 204", async () => {
    const calls: [string, RequestInit][] = [];
    const fake = (async (url: string, init: RequestInit) => {
      calls.push([url, init]);
      return new Response(null, { status: 204 });
    }) as unknown as typeof fetch;
    await sendFeedback("http://api.test/", { rec_id: "r1", kind: "rating", stars: 4.5 }, { fetch: fake });
    expect(calls[0][0]).toBe("http://api.test/api/feedback");
    expect(calls[0][1].method).toBe("POST");
    expect(JSON.parse(String(calls[0][1].body))).toEqual({ rec_id: "r1", kind: "rating", stars: 4.5 });
  });

  it("throws HttpError with the body on refusal", async () => {
    const fake = (async () => new Response('{"type":"error","code":"RATE_LIMITED","hint":"h"}', { status: 429 })) as unknown as typeof fetch;
    await expect(sendFeedback("http://api.test", { rec_id: "r1", kind: "rating", stars: 1 }, { fetch: fake }))
      .rejects.toMatchObject({ status: 429 });
  });
});

describe("reportRequest ('그 밖의 문제' 글)", () => {
  it("sends the trimmed note only with reason other", () => {
    expect(reportRequest("r1", "pl_a", "other", "  영업시간이 바뀌었어요 ")).toEqual(
      { rec_id: "r1", kind: "report", place_id: "pl_a", reason: "other", note: "영업시간이 바뀌었어요" });
    expect(reportRequest("r1", "pl_a", "closed", "적었다가 사유를 바꿈")).toEqual(
      { rec_id: "r1", kind: "report", place_id: "pl_a", reason: "closed" });
    expect(reportRequest("r1", "pl_a", "other", "   ")).toEqual(
      { rec_id: "r1", kind: "report", place_id: "pl_a", reason: "other" });
  });
  it("matches the server limit", () => {
    expect(REPORT_NOTE_MAX).toBe(300);
  });
});

describe("commentRequest (별점 3점 이하 글 의견)", () => {
  it("trims the note and has a 500-char limit, threshold 3 stars", () => {
    expect(commentRequest("r1", "  길이 너무 멀어요 ")).toEqual({ rec_id: "r1", kind: "comment", note: "길이 너무 멀어요" });
    expect(COMMENT_NOTE_MAX).toBe(500);
    expect(COMMENT_STARS_MAX).toBe(3);
  });
  it("returns null when there is nothing to send", () => {
    expect(commentRequest("r1", "   ")).toBeNull();
  });
});

describe("feedbackErrorText", () => {
  it("says what happened and what to do", () => {
    expect(feedbackErrorText(err(429, "RATE_LIMITED"))).toBe("의견을 너무 자주 보냈어요. 한 시간쯤 뒤에 다시 보내 주세요.");
    expect(feedbackErrorText(err(404, "REC_NOT_FOUND"))).toBe("이 추천에는 더 의견을 남길 수 없어요. 새로 추천받은 루트에 남겨 주세요.");
    expect(feedbackErrorText(err(503, "INTERNAL"))).toBe("보내지 못했어요. 잠시 뒤 다시 보내 주세요.");
    expect(feedbackErrorText(new TypeError("Failed to fetch"))).toBe("보내지 못했어요. 잠시 뒤 다시 보내 주세요.");
    expect(feedbackErrorText(new HttpError(500, "not json"))).toBe("보내지 못했어요. 잠시 뒤 다시 보내 주세요.");
  });
});

describe("star rating (0.5~5, half steps)", () => {
  it("picks a half star on the left half of a star and a full star on the right half", () => {
    expect(starsPicked(0, true)).toBe(0.5);
    expect(starsPicked(0, false)).toBe(1);
    expect(starsPicked(3, true)).toBe(3.5);
    expect(starsPicked(4, false)).toBe(5);
  });

  it("fills each of the 5 stars full, half or empty", () => {
    expect([0, 1, 2, 3, 4].map((i) => starFill(3.5, i))).toEqual(["full", "full", "full", "half", "empty"]);
    expect([0, 1, 2, 3, 4].map((i) => starFill(0, i))).toEqual(["empty", "empty", "empty", "empty", "empty"]);
    expect(starFill(5, 4)).toBe("full");
  });

  it("moves by half a star with the keyboard and stays within 0.5~5", () => {
    expect(stepStars(0, 1)).toBe(0.5);
    expect(stepStars(3, 1)).toBe(3.5);
    expect(stepStars(3, -1)).toBe(2.5);
    expect(stepStars(5, 1)).toBe(5);
    expect(stepStars(0.5, -1)).toBe(0.5);
  });

  it("reads the value in Korean for screen readers", () => {
    expect(starsLabel(4.5)).toBe("5점 중 4.5점");
    expect(starsLabel(3)).toBe("5점 중 3점");
    expect(starsLabel(0)).toBe("아직 고르지 않음");
  });

  it("thanks for 2 seconds after submitting", () => {
    expect(THANKS_TEXT).toBe("제출해주셔서 감사합니다!");
    expect(THANKS_HOLD_MS).toBe(2000);
  });
});

describe("report reasons", () => {
  it("matches the server enum in order (contract.py ReportReason)", () => {
    expect(REPORT_REASONS.map((r) => r.value)).toEqual(["closed", "location", "intro", "other"]);
    for (const r of REPORT_REASONS) expect(r.label.length).toBeGreaterThan(0);
  });
});

describe("feedback prompt once per tab (sessionStorage)", () => {
  it("is not asked until marked, then stays asked", () => {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    expect(wasFeedbackAsked(storage)).toBe(false);
    markFeedbackAsked(storage);
    expect(wasFeedbackAsked(storage)).toBe(true);
    expect([...store.keys()]).toEqual([FEEDBACK_ASKED_KEY]);
  });

  it("works without storage (blocked) and never throws", () => {
    const broken = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
    expect(wasFeedbackAsked(undefined)).toBe(false);
    expect(wasFeedbackAsked(broken)).toBe(false);
    expect(() => markFeedbackAsked(broken)).not.toThrow();
    expect(() => markFeedbackAsked(undefined)).not.toThrow();
  });
});
