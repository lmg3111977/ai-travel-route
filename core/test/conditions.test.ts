import { describe, expect, it } from "vitest";
import { addDays, companionFor, formatTripDate } from "../src/conditions";

describe("동행 충돌(D-055, 메인페이지 구현)", () => {
  it("입력 문장이 있고 동행을 고르지 않았으면 비워 보낸다", () => {
    expect(companionFor("가족과 천천히", null)).toBeUndefined();
  });
  it("사용자가 직접 고른 동행은 문장이 있어도 그대로 보낸다", () => {
    expect(companionFor("가족과 천천히", "family")).toBe("family");
    expect(companionFor("가족과 천천히", "solo")).toBe("solo");
  });
  it("문장이 없으면(공백뿐 포함) 고르지 않은 동행은 기존 기본값 혼자", () => {
    expect(companionFor("", null)).toBe("solo");
    expect(companionFor("   ", null)).toBe("solo");
    expect(companionFor(null, "couple")).toBe("couple");
  });
});

describe("여행 날짜 표시", () => {
  it("YYYY-MM-DD를 'M월 D일 (요일)'로", () => {
    expect(formatTripDate("2026-12-10")).toBe("12월 10일 (목)");
    expect(formatTripDate("2027-01-03")).toBe("1월 3일 (일)");
  });
});

describe("addDays", () => {
  it("달·해를 넘긴다", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2027-02-28", 2)).toBe("2027-03-02");
  });
});
