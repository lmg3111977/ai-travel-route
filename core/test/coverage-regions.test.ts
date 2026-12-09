import { describe, expect, it } from "vitest";
import { COVERAGE_REGIONS, coverageDetail, coverageSummary, type CoverageRegion } from "../src/coverage-regions";

const only = (...ids: string[]): CoverageRegion[] => COVERAGE_REGIONS.map((r) => ({ ...r, included: ids.includes(r.id) }));

describe("추천 범위 권역 목록", () => {
  it("8권역, id가 겹치지 않음", () => {
    expect(COVERAGE_REGIONS).toHaveLength(8);
    expect(new Set(COVERAGE_REGIONS.map((r) => r.id)).size).toBe(8);
  });

  it("D-072 ①: 권역 이름만 있고 근교 도시 이름은 없음", () => {
    expect(Object.keys(COVERAGE_REGIONS[0]).sort()).toEqual(["id", "included", "nameKo"]);
    for (const city of ["교토", "나라", "고베", "오사카"]) {
      expect(coverageSummary() + coverageDetail()).not.toContain(city);
    }
  });

  it("요약: 간사이를 앞에, 개수는 포함 값으로 셈", () => {
    expect(coverageSummary()).toBe("추천 범위: 간사이"); // 기본: 장소 데이터가 있는 간사이만(민규 2026-12-09)
    expect(coverageSummary(COVERAGE_REGIONS.map((r) => ({ ...r, included: true })))).toBe("추천 범위: 간사이 등 8개 권역");
    expect(coverageSummary(only("kansai"))).toBe("추천 범위: 간사이");
    expect(coverageSummary(only("kanto", "kyushu"))).toBe("추천 범위: 간토 등 2개 권역");
    expect(coverageSummary(only())).toBe("추천 범위: 준비 중");
  });

  it("글 설명: 포함 값을 바꾸면 포함·제외 목록이 같이 바뀜", () => {
    expect(coverageDetail(only("kansai", "kanto"))).toBe(
      "추천 범위: 간토, 간사이. 범위 밖: 홋카이도, 도호쿠, 주부, 주고쿠·시코쿠, 규슈, 오키나와.",
    );
    expect(coverageDetail()).toBe("추천 범위: 간사이. 범위 밖: 홋카이도, 도호쿠, 간토, 주부, 주고쿠·시코쿠, 규슈, 오키나와.");
    expect(coverageDetail(COVERAGE_REGIONS.map((r) => ({ ...r, included: true })))).not.toContain("범위 밖");
    expect(coverageDetail(only())).toBe("추천 범위가 아직 없어요.");
  });
});
