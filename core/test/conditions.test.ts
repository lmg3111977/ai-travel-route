import { describe, expect, it } from "vitest";
import { addDays, formatTripDate } from "../src/conditions";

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
