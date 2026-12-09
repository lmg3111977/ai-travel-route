/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { TEXT_PAIRS, color, contrastRatio, cssVars } from "../src/design-tokens";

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

  it.each(TEXT_PAIRS)("text $text on $bg ($use) meets WCAG AA 4.5:1", ({ text, bg }) => {
    expect(contrastRatio(color[text], color[bg])).toBeGreaterThanOrEqual(4.5);
  });
});
