import { describe, expect, it } from "vitest";
import { checkDate, flowDigits, padSegment, parseDateText, submitDate } from "../src/date-input";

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
    expect(checkDate(["2027", "02", "30"], min, max)).toEqual({ error: "없는 날짜예요. 월과 일을 확인해 주세요.", bad: 2 });
    expect(checkDate(["2026", "13", "01"], min, max)).toEqual({ error: "없는 날짜예요. 월과 일을 확인해 주세요.", bad: 1 });
    expect(checkDate(["2026", "00", "01"], min, max).bad).toBe(1);
    expect(checkDate(["2026", "12", "08"], min, max)).toEqual({ error: "2026-12-09부터 2027-03-09까지 고를 수 있어요.", bad: 0 });
    expect(checkDate(["2027", "03", "10"], min, max).error).toContain("까지 고를 수 있어요");
    expect(checkDate(["2026", "12", "25"], min, max)).toEqual({ date: "2026-12-25" });
  });
});

describe("제출 때 검사(설계/디자인/screens/메인.md 3절 \"제출 때 검사\" ①~⑧)", () => {
  const min = "2026-12-09", max = "2027-03-09";
  it("④ 세 칸이 모두 비면 검사하지 않는다(null = 그 전 날짜로 보냄)", () => {
    expect(submitDate(["", "", ""], min, max)).toBeNull();
  });
  it("① 연도만 → 월·일을 입력하라고, 덜 찬 칸 모두 표시·초점은 맨 앞 덜 찬 칸", () => {
    expect(submitDate(["2026", "", ""], min, max)).toEqual({
      values: ["2026", "", ""], error: "월·일을 입력해 주세요.", bad: [1, 2] });
  });
  it("⑧ 연도 1~3자리 → 연도 4자리 안내, 덜 찬 칸 모두 표시", () => {
    expect(submitDate(["202", "", ""], min, max)).toEqual({
      values: ["202", "", ""], error: "연도는 4자리로 입력해 주세요.", bad: [0, 1, 2] });
  });
  it("빠진 칸 이름을 앞에서부터 ·로 잇고 조사는 마지막 칸에 맞춘다", () => {
    expect(submitDate(["2026", "12", ""], min, max)?.error).toBe("일을 입력해 주세요.");
    expect(submitDate(["", "12", "25"], min, max)?.error).toBe("연도를 입력해 주세요.");
    expect(submitDate(["", "12", ""], min, max)?.error).toBe("연도·일을 입력해 주세요.");
    expect(submitDate(["2026", "", "25"], min, max)?.bad).toEqual([1]);
  });
  it("⑦ 한 자리 월·일은 0을 붙여 찬 것으로 보고 맞으면 그 날짜", () => {
    expect(submitDate(["2027", "01", "1"], min, max)).toEqual({ values: ["2027", "01", "01"], date: "2027-01-01", bad: [] });
    expect(submitDate(["2027", "1", "5"], min, max)).toEqual({ values: ["2027", "01", "05"], date: "2027-01-05", bad: [] });
  });
  it("② 없는 날짜 → 일 칸(월이 1~12 밖이면 월 칸)", () => {
    expect(submitDate(["2027", "02", "30"], min, max)).toEqual({
      values: ["2027", "02", "30"], error: "없는 날짜예요. 월과 일을 확인해 주세요.", bad: [2] });
    expect(submitDate(["2027", "13", "1"], min, max)?.bad).toEqual([1]);
  });
  it("③ 범위 밖 → 연도 칸", () => {
    expect(submitDate(["2000", "01", "05"], min, max)).toEqual({
      values: ["2000", "01", "05"], error: "2026-12-09부터 2027-03-09까지 고를 수 있어요.", bad: [0] });
  });
});
