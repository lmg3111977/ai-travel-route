import { describe, expect, it } from "vitest";
import { addDays, baseCityRowText, buildRouteRequest, defaultConditions, formatTripDate, rangeRowText, rangeSummary } from "../src/conditions";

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

describe("P2 이동 범위·걷기 적게·기준 도시", () => {
  it("기본 조건: range city · less_walking false · base_city auto, 요청 본문에 늘 들어간다", () => {
    const f = defaultConditions();
    expect(f).toMatchObject({ range: "city", less_walking: false, base_city: "auto" });
    const body = buildRouteRequest(f, { turnstile_token: null, exclude_ids: [] });
    expect(body).toMatchObject({ range: "city", less_walking: false, base_city: "auto" });
  });

  it("한 동네 위주 + 걷기 적게 → 본문 값과 접힌 줄·결과 요약 문구", () => {
    const f = { ...defaultConditions(), range: "near" as const, less_walking: true };
    expect(buildRouteRequest(f, {})).toMatchObject({ range: "near", less_walking: true });
    expect(rangeRowText(f)).toEqual({ text: "한 동네 위주 · 걷기 적게", dflt: false });
    expect(rangeSummary(f)).toBe("한 동네 위주 · 걷기 적게");
  });

  it("이동 범위 줄: 둘 다 기본일 때만 기본 표시", () => {
    const d = defaultConditions();
    expect(rangeRowText(d)).toEqual({ text: "시내 곳곳", dflt: true });
    expect(rangeRowText({ ...d, range: "far" })).toEqual({ text: "멀어도 괜찮아요", dflt: false });
    expect(rangeRowText({ ...d, less_walking: true })).toEqual({ text: "시내 곳곳 · 걷기 적게", dflt: false });
    expect(rangeSummary(d)).toBe("시내 곳곳");
  });

  it("기준 도시 줄: 자동은 기본, 오사카는 아님", () => {
    expect(baseCityRowText("auto")).toEqual({ text: "자동", dflt: true });
    expect(baseCityRowText("osaka")).toEqual({ text: "오사카", dflt: false });
  });
});
