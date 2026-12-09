import { describe, expect, it } from "vitest";
import { CRASH_NOTICE, errorNotice, isOwnRejection, isOwnScriptError, noticeFor, relaxSuggestions, type RelaxForm } from "../src/notices";

const form: RelaxForm = {
  duration: "half", start_time: "10:00", budget: "low", themes: ["cafe"], lesser_known: "high",
};

describe("errorNotice", () => {
  // 요구 변경(출시 감사 A20·A21, 2026-12-09): 한도·사람 확인의 서버 hint는 늘 같은 합니다체 고정 문장이라
  // 화면 문구(해요체, 설계/디자인/screens/대기.md 5절)로 바꿔 보여 준다. 그래서 "hint를 그대로 둔다"는 기대를 바꿨다.
  it("shows friendly limit screens for each 429 kind in the screen's own wording", () => {
    const ip = errorNotice("RATE_LIMITED", "요청이 너무 잦습니다. 한 시간쯤 뒤에 다시 시도해 주세요");
    expect(ip.kind).toBe("limit");
    expect(ip).toMatchObject({ title: "잠깐 사이에 루트를 너무 많이 만들었어요", detail: "한 시간쯤 뒤에 다시 시도해 주세요." });
    const cap = errorNotice("DAILY_CAP", "오늘 추천 횟수를 다 썼습니다.");
    expect(cap.kind).toBe("limit");
    expect(cap.title).toMatch(/오늘/);
    const google = errorNotice("DAILY_CAP", "지도 서비스의 하루 사용량을 다 썼습니다.", "google");
    expect(google.title).toMatch(/지도/);   // 같은 DAILY_CAP이어도 구글 카운터는 제목이 다르다
    expect(google.title).not.toBe(cap.title);
    expect(cap.detail).toBe("내일(한국 시간 자정 이후) 다시 시도해 주세요.");
    expect(google.detail).toBe("한국 시간 오후 4~5시(미국 서부 자정)에 다시 쓸 수 있어요.");
    expect(errorNotice("DAILY_CAP", "", "google").detail).toBe(google.detail); // 빈 hint도 언제 되는지 보임(A21)
  });

  it("bot check failure tells what to press on the waiting screen, not the server's checkbox text", () => {
    expect(errorNotice("BOT_CHECK_FAILED", "자동 요청 확인에 실패했습니다. 확인 상자를 다시 체크해 주세요").detail)
      .toBe("[조건 바꾸기]로 돌아가 [루트 만들기]를 다시 눌러 주세요. 확인 상자가 보이면 체크해 주세요.");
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
