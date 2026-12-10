import { describe, expect, it } from "vitest";
import { mustVisitClosedNotice, mustVisitUnmatchedNotice } from "../src/must-visit-notice";

describe("mustVisitClosedNotice (휴무 띠)", () => {
  it("비면 null", () => {
    expect(mustVisitClosedNotice([], "2026-12-13")).toBeNull();
  });
  it("1곳: 제목 단수, 여행 날짜와 같은 요일이면 'M/D(요일) 휴무'", () => {
    // 2026-12-13 = 일요일(ISO 7)
    const n = mustVisitClosedNotice([{ id: "a", name_ko: "도톤보리", weekday: 7 }], "2026-12-13")!;
    expect(n.title).toBe("꼭 갈 곳이 휴무일이에요");
    expect(n.items).toEqual(["도톤보리 — 12/13(일) 휴무"]);
    expect(n.detail).toBe("루트에는 그대로 넣었어요. 바꾸려면 카드의 [다른 곳으로 바꾸기]를 눌러 주세요.");
  });
  it("요일이 여행 날짜와 다르면 '{요일}요일 휴무'", () => {
    const n = mustVisitClosedNotice([{ id: "a", name_ko: "A", weekday: 2 }], "2026-12-13")!;
    expect(n.items).toEqual(["A — 화요일 휴무"]);
  });
  it("2곳 이상: 제목에 곳 수", () => {
    const n = mustVisitClosedNotice([{ id: "a", name_ko: "A", weekday: 7 }, { id: "b", name_ko: "B", weekday: 1 }], "2026-12-13")!;
    expect(n.title).toBe("꼭 갈 곳 2곳이 휴무일이에요");
    expect(n.items).toEqual(["A — 12/13(일) 휴무", "B — 월요일 휴무"]);
  });
  it("ISO 1~7이 월~일로 바뀐다(날짜가 일치할 때의 괄호 요일로 확인)", () => {
    // 2026-12-07 = 월요일부터 12-13 일요일까지
    "월화수목금토일".split("").forEach((wd, i) => {
      const n = mustVisitClosedNotice([{ id: "a", name_ko: "A", weekday: i + 1 }], `2026-12-${String(7 + i).padStart(2, "0")}`)!;
      expect(n.items[0]).toBe(`A — 12/${7 + i}(${wd}) 휴무`);
    });
  });
});

describe("mustVisitUnmatchedNotice (찾지 못함 띠)", () => {
  it("비면 null", () => {
    expect(mustVisitUnmatchedNotice([])).toBeNull();
  });
  it("1곳", () => {
    const n = mustVisitUnmatchedNotice(["없는곳"])!;
    expect(n.title).toBe("꼭 갈 곳을 찾지 못했어요");
    expect(n.items).toEqual([{ text: "'없는곳' — 등록된 장소에서 찾지 못했어요", custom: false }]);
    expect(n.more).toBe(0);
    expect(n.details).toEqual(["'꼭 갈 곳' 줄에서 장소 이름으로 찾아 고를 수 있어요."]);
  });
  it("2~3곳: 모두 줄로, more 0", () => {
    const n = mustVisitUnmatchedNotice(["a", "b", "c"])!;
    expect(n.title).toBe("꼭 갈 곳 3곳을 찾지 못했어요");
    expect(n.items).toHaveLength(3);
    expect(n.more).toBe(0);
  });
  it("4곳 이상: 줄은 3개, 나머지는 more(화면이 '외 M곳')", () => {
    const n = mustVisitUnmatchedNotice(["a", "b", "c", "d", "e"])!;
    expect(n.title).toBe("꼭 갈 곳 5곳을 찾지 못했어요");
    expect(n.items.map((i) => i.text)).toEqual(["'a' — 등록된 장소에서 찾지 못했어요", "'b' — 등록된 장소에서 찾지 못했어요", "'c' — 등록된 장소에서 찾지 못했어요"]);
    expect(n.more).toBe(2);
  });
});
