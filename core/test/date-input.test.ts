import { describe, expect, it } from "vitest";
import { checkDate, flowDigits, padSegment, parseDateText } from "../src/date-input";

const empty: [string, string, string] = ["", "", ""];

describe("다른 날짜 세 칸(설계/디자인/screens/메인.md 3절)", () => {
  it("연도 4자리 → 월 칸, 월 2자리 → 일 칸으로 넘긴다", () => {
    expect(flowDigits(empty, 0, "2026")).toEqual({ values: ["2026", "", ""], focus: 1 });
    expect(flowDigits(["2026", "", ""], 1, "12")).toEqual({ values: ["2026", "12", ""], focus: 2 });
    expect(flowDigits(["2026", "12", ""], 2, "25")).toEqual({ values: ["2026", "12", "25"], focus: 2 });
  });

  it("월 첫 숫자 2~9·일 첫 숫자 4~9는 0을 붙여 끝내고, 월 1·일 1~3은 다음 숫자를 기다린다", () => {
    expect(flowDigits(["2026", "", ""], 1, "3")).toEqual({ values: ["2026", "03", ""], focus: 2 });
    expect(flowDigits(["2026", "", ""], 1, "1")).toEqual({ values: ["2026", "1", ""], focus: 1 });
    expect(flowDigits(["2026", "01", ""], 2, "5")).toEqual({ values: ["2026", "01", "05"], focus: 2 });
    expect(flowDigits(["2026", "01", ""], 2, "3")).toEqual({ values: ["2026", "01", "3"], focus: 2 });
  });

  it("빠른 연속 입력: 한 번에 들어온 여러 숫자를 버리지 않고 앞 칸부터 채운다", () => {
    const a = flowDigits(empty, 0, "2026122");
    expect(a).toEqual({ values: ["2026", "12", "2"], focus: 2 });
    expect(flowDigits(a.values, 2, "25")).toEqual({ values: ["2026", "12", "25"], focus: 2 }); // 이어서 "5"
    expect(flowDigits(empty, 0, "20261225")).toEqual({ values: ["2026", "12", "25"], focus: 2 });
    expect(flowDigits(empty, 0, "202639")).toEqual({ values: ["2026", "03", "09"], focus: 2 });
  });

  it("꽉 찬 칸 끝에 들어온 숫자는 다음 칸으로 넘긴다", () => {
    expect(flowDigits(["2026", "", ""], 0, "20261")).toEqual({ values: ["2026", "1", ""], focus: 1 });
    expect(flowDigits(["2026", "12", ""], 1, "128")).toEqual({ values: ["2026", "12", "08"], focus: 2 });
  });

  it("구분자를 치면 한 자리 월·일에 0을 붙인다(연도는 그대로)", () => {
    expect(padSegment("1", 1)).toBe("01");
    expect(padSegment("12", 1)).toBe("12");
    expect(padSegment("", 2)).toBe("");
    expect(padSegment("202", 0)).toBe("202");
  });

  it("붙여넣기: 구분자 3종·숫자만을 세 칸으로 나눈다", () => {
    for (const t of ["2026-12-10", "2026.12.10", "2026 12 10", "2026/12/10", " 2026-1-5 "]) {
      expect(parseDateText(t)).not.toBeNull();
    }
    expect(parseDateText("2026-12-10")).toEqual(["2026", "12", "10"]);
    expect(parseDateText("2026.1.5")).toEqual(["2026", "01", "05"]);
    expect(parseDateText("20261210")).toEqual(["2026", "12", "10"]);
    expect(parseDateText("202639")).toEqual(["2026", "03", "09"]);
    expect(parseDateText("abc")).toBeNull();
    expect(parseDateText("2026")).toBeNull();
  });

  it("세 칸이 다 차면 없는 날짜·범위 밖을 알리고, 맞으면 YYYY-MM-DD를 돌려준다", () => {
    const min = "2026-12-09", max = "2027-03-09";
    expect(checkDate(["2026", "12", ""], min, max)).toEqual({});
    expect(checkDate(["2027", "02", "30"], min, max)).toEqual({ error: "없는 날짜예요. 월과 일을 확인해 주세요." });
    expect(checkDate(["2026", "13", "01"], min, max)).toEqual({ error: "없는 날짜예요. 월과 일을 확인해 주세요." });
    expect(checkDate(["2026", "12", "08"], min, max)).toEqual({ error: "2026-12-09부터 2027-03-09까지 고를 수 있어요." });
    expect(checkDate(["2027", "03", "10"], min, max).error).toContain("까지 고를 수 있어요");
    expect(checkDate(["2026", "12", "25"], min, max)).toEqual({ date: "2026-12-25" });
  });
});
