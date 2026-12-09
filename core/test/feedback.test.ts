import { describe, expect, it } from "vitest";
import {
  FEEDBACK_ASKED_KEY, REPORT_REASONS, feedbackErrorText, markFeedbackAsked, sendFeedback, wasFeedbackAsked,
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
    await sendFeedback("http://api.test/", { rec_id: "r1", kind: "like" }, { fetch: fake });
    expect(calls[0][0]).toBe("http://api.test/api/feedback");
    expect(calls[0][1].method).toBe("POST");
    expect(JSON.parse(String(calls[0][1].body))).toEqual({ rec_id: "r1", kind: "like" });
  });

  it("throws HttpError with the body on refusal", async () => {
    const fake = (async () => new Response('{"type":"error","code":"RATE_LIMITED","hint":"h"}', { status: 429 })) as unknown as typeof fetch;
    await expect(sendFeedback("http://api.test", { rec_id: "r1", kind: "dislike" }, { fetch: fake }))
      .rejects.toMatchObject({ status: 429 });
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
