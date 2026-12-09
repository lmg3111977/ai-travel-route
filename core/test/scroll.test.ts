import { describe, expect, it } from "vitest";
import { minScrollDelta } from "../src/scroll";

// 스크롤 칸(view)과 카드(el)의 화면 위·아래 y. 결과 = 칸의 scrollTop에 더할 값
describe("minScrollDelta (지도에서 고른 카드를 최소한으로 보이게)", () => {
  const view = { top: 100, bottom: 500 };

  it("카드가 칸 안에 다 보이면 0(가장자리에 딱 붙어도)", () => {
    expect(minScrollDelta(view, { top: 200, bottom: 300 })).toBe(0);
    expect(minScrollDelta(view, { top: 100, bottom: 500 })).toBe(0);
  });

  it("아래로 잘리면 카드 아래 끝이 칸 아래 끝(여백 8) 안에 오는 만큼만 내린다", () => {
    expect(minScrollDelta(view, { top: 450, bottom: 560 })).toBe(560 - (500 - 8));
  });

  it("위로 잘리면 카드 위 끝이 칸 위 끝(여백 8) 안에 오는 만큼만 올린다", () => {
    expect(minScrollDelta(view, { top: 40, bottom: 150 })).toBe(40 - (100 + 8));
  });

  it("칸 밖 멀리 있어도 같은 규칙(아래면 아래 끝 맞춤)", () => {
    expect(minScrollDelta(view, { top: 900, bottom: 1000 })).toBe(1000 - 492);
  });

  it("카드가 칸보다 크면 위 끝을 맞춘다(제목부터 보이게)", () => {
    expect(minScrollDelta(view, { top: 300, bottom: 900 })).toBe(300 - 108);
    expect(minScrollDelta(view, { top: 50, bottom: 600 })).toBe(50 - 108);
  });
});
