import { describe, expect, it } from "vitest";
import { DISCLAIMER, LEGAL_DOCS, parseInline, parseLegal } from "../src/legal";

describe("parseInline", () => {
  it("굵게·링크·일반 글을 순서대로 나눈다", () => {
    expect(parseInline("가 **나** [다](https://x.test/a) 라")).toEqual([
      { t: "text", v: "가 " }, { t: "b", v: "나" }, { t: "text", v: " " },
      { t: "a", v: "다", href: "https://x.test/a" }, { t: "text", v: " 라" },
    ]);
  });
});

describe("parseLegal", () => {
  it("제목·소제목·문단·목록·표를 나눈다(CRLF도)", () => {
    const md = "# 제목\r\n\r\n## 1. 절\r\n\r\n첫 줄\r\n이어짐\r\n\r\n- 가\r\n- **나**\r\n\r\n| 머리1 | 머리2 |\r\n|---|---|\r\n| [링크](/x) | 값 |";
    expect(parseLegal(md)).toEqual([
      { t: "h1", inl: [{ t: "text", v: "제목" }] },
      { t: "h2", inl: [{ t: "text", v: "1. 절" }] },
      { t: "p", inl: [{ t: "text", v: "첫 줄 이어짐" }] },
      { t: "ul", items: [[{ t: "text", v: "가" }], [{ t: "b", v: "나" }]] },
      { t: "table", head: [[{ t: "text", v: "머리1" }], [{ t: "text", v: "머리2" }]],
        rows: [[[{ t: "a", v: "링크", href: "/x" }], [{ t: "text", v: "값" }]]] },
    ]);
  });

  it("게시본 표는 모든 줄의 칸 수가 머리줄과 같다", () => {
    for (const blocks of Object.values(LEGAL_DOCS)) {
      for (const b of blocks) if (b.t === "table") for (const r of b.rows) expect(r).toHaveLength(b.head.length);
    }
  });
});

it("면책 문구는 초안 (c) 2안", () => {
  expect(DISCLAIMER).toBe("추천과 소개는 AI가 만들어 틀릴 수 있어요. 방문 전 영업 여부와 경로를 직접 확인해 주세요.");
});
