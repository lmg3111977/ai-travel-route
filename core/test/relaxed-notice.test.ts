import { describe, expect, it } from "vitest";
import { relaxedNotice } from "../src/relaxed-notice";

describe("완화 안내 문구", () => {
  it("비었거나 없으면 안내 없음", () => {
    expect(relaxedNotice([], "city", 5)).toBeNull();
    expect(relaxedNotice(undefined, "city", 5)).toBeNull();
  });
  it("radius만: 제목 '찾는 범위를 넓혔어요', 본문에 고른 단계 이름", () => {
    expect(relaxedNotice(["radius"], "near", 5)).toEqual({
      title: "찾는 범위를 넓혔어요",
      lines: ["'한 동네 위주' 안에서는 맞는 곳이 모자라 조금 더 넓게 골랐어요."],
    });
  });
  it("leg_cap만: 제목 '이동이 긴 구간이 있어요'", () => {
    expect(relaxedNotice(["leg_cap"], "city", 5)).toEqual({
      title: "이동이 긴 구간이 있어요",
      lines: ["가까운 곳만으로는 루트를 잇기 어려워 한 구간 이동을 평소보다 길게 잡았어요."],
    });
  });
  it("여러 개면 제목은 count > leg_cap > radius, 본문은 radius → leg_cap → count 순(들어온 순서와 무관)", () => {
    const n = relaxedNotice(["count", "radius"], "city", 3)!;
    expect(n.title).toBe("3곳으로 골랐어요");
    expect(n.lines).toEqual([
      "'시내 곳곳' 안에서는 맞는 곳이 모자라 조금 더 넓게 골랐어요.",
      "조건에 맞는 곳이 모자라 평소보다 적게 골랐어요.",
    ]);
    expect(relaxedNotice(["radius", "leg_cap"], "far", 4)!.title).toBe("이동이 긴 구간이 있어요");
  });
  it("모르는 값은 무시한다", () => {
    expect(relaxedNotice(["zzz" as never], "city", 3)).toBeNull();
  });
});
