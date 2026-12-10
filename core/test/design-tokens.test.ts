/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { TEXT_PAIRS, color, contrastRatio, cssVars, dayColor } from "../src/design-tokens";

/** tokens.css의 :root 안 `--이름: 값;`을 모두 읽는다. */
function readVars(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of text.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/g)) out[m[1]] = m[2].trim();
  return out;
}

const css = readFileSync(new URL("../../web-vue/src/tokens.css", import.meta.url), "utf8");

describe("design tokens", () => {
  it("web-vue tokens.css has exactly the same variables and values as the core module", () => {
    expect(readVars(css)).toEqual(cssVars());
  });

  it("names CSS variables by group and kebab-case key", () => {
    const v = cssVars();
    expect(v["--color-route"]).toBe(color.route);
    expect(v["--color-route-soft"]).toBe(color.routeSoft);
    expect(v["--space-md"]).toBe("12px");
  });

  it("computes WCAG contrast like the reference values", () => {
    expect(contrastRatio("#000000", "#ffffff")).toBeCloseTo(21, 5);
    expect(contrastRatio("#ffffff", "#ffffff")).toBeCloseTo(1, 5);
    expect(contrastRatio("#767676", "#ffffff")).toBeCloseTo(4.54, 2);
  });

  it("D-059 새 토큰 3개: 입력·선택 테두리는 흰 바탕·surface 위 3:1(WCAG 1.4.11)", () => {
    const v = cssVars();
    expect([v["--color-line-input"], v["--font-size-display"], v["--size-col"]]).toEqual(["#848f9b", "28px", "640px"]);
    expect(contrastRatio(color.lineInput, color.bg)).toBeGreaterThanOrEqual(3);
    expect(contrastRatio(color.lineInput, color.surface)).toBeGreaterThanOrEqual(3);
  });

  it("P5 날짜별 색: 토큰은 모두 67개, day2~day7은 --color-day-N 이름이고 tokens.css와 같다", () => {
    const v = cssVars();
    expect(Object.keys(v)).toHaveLength(67);
    for (const n of [2, 3, 4, 5, 6, 7]) expect(v[`--color-day-${n}`]).toBe(color[`day${n}` as "day2"]);
    expect(Object.keys(v).filter((k) => k.startsWith("--color-day-"))).toHaveLength(6);
  });

  it("M8·M9 모션 토큰 3개: fly 600ms·settle 240ms·fly-easing", () => {
    const v = cssVars();
    expect([v["--motion-fly"], v["--motion-settle"], v["--motion-fly-easing"]]).toEqual(["600ms", "240ms", "cubic-bezier(0.2, 0, 0, 1)"]);
  });

  it("P5 날짜별 색: 2~7일차는 흰 바탕 4.5:1·지도 바탕 3:1 이상이고 route·est·pick 및 서로 다르다", () => {
    const days = [1, 2, 3, 4, 5, 6, 7].map(dayColor);
    expect(days[0]).toBe(color.route);
    for (const c of days.slice(1)) {
      expect(contrastRatio(c, color.bg)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(c, color.mapBg)).toBeGreaterThanOrEqual(3);
    }
    const all = [...days, color.est, color.pick];
    expect(new Set(all).size).toBe(all.length);
    expect(dayColor(8)).toBe(color.route); // 7일 넘으면 돈다(계약은 7일까지)
  });

  it.each(TEXT_PAIRS)("text $text on $bg ($use) meets WCAG AA 4.5:1", ({ text, bg }) => {
    expect(contrastRatio(color[text], color[bg])).toBeGreaterThanOrEqual(4.5);
  });
});
