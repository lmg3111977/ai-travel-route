import { describe, expect, it } from "vitest";
import { errorNotice, relaxSuggestions, type RelaxForm } from "../src/notices";

const form: RelaxForm = {
  duration: "half", budget: "low", themes: ["cafe"], lesser_known: "high",
};

describe("errorNotice", () => {
  it("shows friendly limit screens for each 429 kind and keeps the server hint", () => {
    const ip = errorNotice("RATE_LIMITED", "한 시간쯤 뒤에");
    expect(ip.kind).toBe("limit");
    expect(ip.detail).toContain("한 시간쯤 뒤에");
    const cap = errorNotice("DAILY_CAP", "오늘 추천 횟수를 다 썼습니다.");
    expect(cap.kind).toBe("limit");
    expect(cap.title).toMatch(/오늘/);
    const google = errorNotice("DAILY_CAP", "지도 서비스의 하루 사용량을 다 썼습니다.");
    expect(google.title).toMatch(/지도/);   // 같은 DAILY_CAP이어도 구글 카운터는 제목이 다르다
    expect(google.title).not.toBe(cap.title);
  });

  it("falls back to fixed text when the hint is empty", () => {
    expect(errorNotice("RATE_LIMITED").detail.length).toBeGreaterThan(0);
    expect(errorNotice("DAILY_CAP").detail).toMatch(/내일/);
  });

  it("marks bot check failure and relax-able errors", () => {
    expect(errorNotice("BOT_CHECK_FAILED").kind).toBe("bot");
    expect(errorNotice("NOT_ENOUGH_CANDIDATES", "후보 9곳").kind).toBe("relax");
    expect(errorNotice("INTERNAL").kind).toBe("retry");
    expect(errorNotice("UPSTREAM_TIMEOUT").kind).toBe("retry");
  });
});

describe("relaxSuggestions", () => {
  it("suggests widening every narrow condition, one change each", () => {
    const s = relaxSuggestions(form);
    expect(s.map((x) => Object.keys(x.patch)[0])).toEqual(["themes", "lesser_known", "budget", "duration"]);
    expect(s[0].patch.themes).toEqual(["cafe", "sight"]);
    expect(s[1].patch.lesser_known).toBe("mid");
    expect(s[2].patch.budget).toBe("mid");
    expect(s[3].patch.duration).toBe("full");
    for (const x of s) expect(x.label.length).toBeGreaterThan(0);
  });

  it("returns nothing when conditions are already the widest", () => {
    expect(relaxSuggestions({ duration: "full", budget: "high", themes: ["sight", "food", "cafe"],
      lesser_known: "low" })).toEqual([]);
  });
});
