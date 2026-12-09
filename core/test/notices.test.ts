import { describe, expect, it } from "vitest";
import { CRASH_NOTICE, errorNotice, isOwnRejection, isOwnScriptError, noticeFor, relaxSuggestions, type RelaxForm } from "../src/notices";

const form: RelaxForm = {
  duration: "half", start_time: "10:00", budget: "low", themes: ["cafe"], lesser_known: "high",
};

describe("errorNotice", () => {
  it("shows friendly limit screens for each 429 kind and keeps the server hint", () => {
    const ip = errorNotice("RATE_LIMITED", "한 시간쯤 뒤에");
    expect(ip.kind).toBe("limit");
    expect(ip.detail).toContain("한 시간쯤 뒤에");
    const cap = errorNotice("DAILY_CAP", "오늘 추천 횟수를 다 썼습니다.");
    expect(cap.kind).toBe("limit");
    expect(cap.title).toMatch(/오늘/);
    const google = errorNotice("DAILY_CAP", "지도 서비스의 하루 사용량을 다 썼습니다.", "google");
    expect(google.title).toMatch(/지도/);   // 같은 DAILY_CAP이어도 구글 카운터는 제목이 다르다
    expect(google.title).not.toBe(cap.title);
  });

  it("tells the two DAILY_CAP kinds apart by the contract field, not by hint wording", () => {
    expect(errorNotice("DAILY_CAP", "하루 사용량을 다 썼습니다", "google").title).toMatch(/지도/);
    expect(errorNotice("DAILY_CAP", "지도 문구가 들어간 서비스 상한", "service").title).not.toMatch(/지도/);
  });

  it("still recognises the google cap from an older server without the field", () => {
    expect(errorNotice("DAILY_CAP", "지도 서비스의 하루 사용량을 다 썼습니다.").title).toMatch(/지도/);
  });

  it("shows the Korean field names the server sends for 422", () => {
    const n = errorNotice("INVALID_REQUEST", "다시 확인할 항목: 여행 날짜");
    expect(n.kind).toBe("invalid");
    expect(n.detail).toContain("여행 날짜");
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
    expect(relaxSuggestions({ duration: "full", start_time: "10:00", budget: "high", themes: ["sight", "food", "cafe"],
      lesser_known: "low" })).toEqual([]);
  });

  it("clamps the start time to the full-day limit when suggesting a full day", () => {
    const late = relaxSuggestions({ duration: "half", start_time: "15:00", budget: "mid", themes: ["sight"], lesser_known: "mid" });
    expect(late.find((x) => x.label.startsWith("하루 일정으로"))?.patch).toEqual({ duration: "full", start_time: "14:00" });
    const early = relaxSuggestions({ ...form, start_time: "10:00" });
    expect(early.find((x) => x.label.startsWith("하루 일정으로"))?.patch.start_time).toBe("10:00");
  });
});

describe("noticeFor", () => {
  const widest: RelaxForm = { duration: "full", start_time: "10:00", budget: "high", themes: ["sight", "food", "cafe"], lesser_known: "low" };

  it("offers relax buttons when a condition can be widened", () => {
    const { notice, suggestions } = noticeFor({ code: "NOT_ENOUGH_CANDIDATES", hint: "후보 9곳" }, form);
    expect(suggestions.length).toBeGreaterThan(0);
    expect(notice.detail).toMatch(/넓혀/);
  });

  it("does not say 'widen as below' when there is nothing to widen", () => {
    const { notice, suggestions } = noticeFor({ code: "NOT_ENOUGH_CANDIDATES", hint: "후보 9곳" }, widest);
    expect(suggestions).toEqual([]);
    expect(notice.detail).not.toMatch(/아래/);
    expect(notice.detail).toMatch(/출발 지점|날짜/);
  });
});

describe("crash notice (L2)", () => {
  it("counts only this site's script errors, not cross-origin or third-party ones", () => {
    const origin = "https://ai-travel-route.cacarun37.workers.dev";
    expect(isOwnScriptError({ message: "x is undefined", filename: `${origin}/assets/index-abc.js` }, origin)).toBe(true);
    expect(isOwnScriptError({ message: "boom", filename: "https://maps.googleapis.com/maps/api/js" }, origin)).toBe(false);
    expect(isOwnScriptError({ message: "Script error.", filename: "" }, origin)).toBe(false);
    expect(isOwnScriptError({ message: "boom", filename: `${origin}.evil.example/x.js` }, origin)).toBe(false);
    expect(CRASH_NOTICE).toContain("새로고침");
    const own = new Error("ours");
    own.stack = `TypeError: ours\n    at run (${origin}/assets/index-abc.js:1:10)`;
    expect(isOwnRejection(own, origin)).toBe(true);
    const maps = new Error("maps");
    maps.stack = "Error: maps\n    at x (https://maps.googleapis.com/maps-api-v3/api/js/main.js:1:2)";
    expect(isOwnRejection(maps, origin)).toBe(false);
    expect(isOwnRejection("plain string", origin)).toBe(false);
  });
});
