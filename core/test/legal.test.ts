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

// ── 개정 고지(2026-12-10): 시행일 전 = 이전판 + 안내, 시행일부터 = 새 판 ──────────────
import {
  LEGAL_CHANGES, LEGAL_EFFECTIVE_DATE, LEGAL_PREV_DOCS, defaultLegalVersion, legalChangeTag, legalPhase, longDate, monthDay, seoulDate, type Block,
} from "../src/legal";

const plain = (blocks: Block[]) => JSON.stringify(blocks);

describe("시행일 판정(서울 기준)", () => {
  it("시행일은 2026-12-18", () => expect(LEGAL_EFFECTIVE_DATE).toBe("2026-12-18"));

  it("경계: 12-17 23:59(서울)는 고지 기간, 12-18 00:00(서울)부터 시행", () => {
    expect(legalPhase(new Date("2026-12-17T23:59:59+09:00"))).toBe("notice");
    expect(legalPhase(new Date("2026-12-18T00:00:00+09:00"))).toBe("effective");
    expect(defaultLegalVersion(new Date("2026-12-17T23:59:59+09:00"))).toBe("prev");
    expect(defaultLegalVersion(new Date("2026-12-18T00:00:00+09:00"))).toBe("new");
  });

  it("브라우저 시간대와 무관: UTC 12-17 15:00 = 서울 12-18 00:00", () => {
    expect(seoulDate(new Date("2026-12-17T15:00:00Z"))).toBe("2026-12-18");
    expect(legalPhase(new Date("2026-12-17T15:00:00Z"))).toBe("effective");
    expect(legalPhase(new Date("2026-12-17T14:59:59Z"))).toBe("notice");
    // 뉴욕(UTC-5) 브라우저의 12-17 19:00은 서울 12-18 09:00
    expect(legalPhase(new Date("2026-12-17T19:00:00-05:00"))).toBe("effective");
    // 로스앤젤레스 12-17 06:00(UTC-8)은 서울 12-17 23:00 → 아직 고지 기간
    expect(legalPhase(new Date("2026-12-17T06:00:00-08:00"))).toBe("notice");
  });

  it("푸터 꼬리표는 고지 기간에만", () => {
    expect(legalChangeTag(new Date("2026-12-10T09:00:00+09:00"))).toBe("(12월 18일 변경)");
    expect(legalChangeTag(new Date("2026-12-17T23:59:00+09:00"))).toBe("(12월 18일 변경)");
    expect(legalChangeTag(new Date("2026-12-18T00:00:00+09:00"))).toBe("");
  });

  it("날짜 글 모양", () => {
    expect(monthDay("2026-12-09")).toBe("12월 9일");
    expect(longDate("2026-12-18")).toBe("2026년 12월 18일");
  });
});

describe("새 판·이전판 문구", () => {
  const text = (b: Block[]) => JSON.stringify(b);
  it("새 약관: 제2조에 오사카·당일이 없고 대중교통 시간, 시행일은 상수에서", () => {
    const t = text(LEGAL_DOCS["/terms"]);
    expect(t).not.toContain("오사카");
    expect(t).not.toContain("당일");
    expect(t).toContain("대중교통 시간");
    expect(t).not.toContain("전철");
    expect(t).toContain("2026년 12월 9일부터 적용했고, 2026년 12월 18일 개정판을 적용합니다");
    expect(t).not.toContain("{시행일}");
  });
  it("새 방침: 13절 개정 이력, 별점 글 줄 있음", () => {
    const t = text(LEGAL_DOCS["/privacy"]);
    expect(t).toContain("2026년 12월 9일부터 적용했고, 2026년 12월 18일 개정판을 적용합니다");
    expect(t).toContain("별점이 3점 이하일 때 적은 글(선택, 최대 500자)");
    expect(t).not.toContain("{시행일}");
  });
  it("이전판은 12월 9일 게시 당시 그대로(약관은 오사카 당일·전철, 방침은 별점 글 줄 없음)", () => {
    const t = text(LEGAL_PREV_DOCS["/terms"]);
    expect(t).toContain("일본 오사카 당일 여행 루트");
    expect(t).toContain("전철 시간");
    expect(t).toContain("이 약관은 2026년 12월 9일부터 적용합니다.");
    const p = text(LEGAL_PREV_DOCS["/privacy"]);
    expect(p).not.toContain("별점이 3점 이하");
    expect(p).toContain("이 방침은 2026년 12월 9일부터 적용합니다.");
  });
  it("바뀌는 내용 요약: 2~4줄, 줄마다 따옴표 안 낱말이 새 판·이전판의 맞는 쪽에만 있다", () => {
    // [새 판에 있어야 할 말, 새 판에서 빠져야 해서 이전판에만 있는 말]
    const quoted: Record<string, { inNew: string[]; onlyPrev: string[] }> = {
      "/terms": { inNew: ["여행 루트", "대중교통 시간"], onlyPrev: ["일본 오사카 당일", "전철 시간"] },
      "/privacy": { inNew: ["별점이 3점 이하일 때 적은 글(선택, 최대 500자)", "검색어와 고른 장소"], onlyPrev: [] },
    };
    for (const [path, lines] of Object.entries(LEGAL_CHANGES)) {
      const p = path as keyof typeof LEGAL_DOCS;
      expect(lines.length).toBeGreaterThanOrEqual(2);
      expect(lines.length).toBeLessThanOrEqual(4);
      const { inNew, onlyPrev } = quoted[path];
      const summary = lines.join("\n");
      for (const w of [...inNew, ...onlyPrev]) expect(summary).toContain(`"${w}"`); // 요약이 이 낱말을 실제로 가리킴
      expect([...summary.matchAll(/"([^"]+)"/g)].map((m) => m[1]).sort()).toEqual([...inNew, ...onlyPrev].sort()); // 따옴표 낱말은 이 목록뿐
      for (const w of inNew) { expect(text(LEGAL_DOCS[p])).toContain(w); }
      for (const w of onlyPrev) { expect(text(LEGAL_DOCS[p])).not.toContain(w); expect(text(LEGAL_PREV_DOCS[p])).toContain(w); }
      expect(text(LEGAL_PREV_DOCS[p])).not.toContain("개정판을 적용합니다");
      for (const w of inNew.filter((x) => x.startsWith("별점"))) expect(text(LEGAL_PREV_DOCS[p])).not.toContain(w); // 방침: 이전판에는 없던 항목
    }
  });
  it("새 방침 7절: 꼭 갈 곳 지도 고르기 창의 검색어·장소가 브라우저에서 Google로 직접 가고 저장하지 않는다 / 이전판 7절은 그대로", () => {
    const sec7 = (b: Block[]) => {
      const i = b.findIndex((x) => x.t === "h2" && plain([x]).includes("7. 이용자가 브라우저에서 직접 연결하는 외부 서비스"));
      expect(i).toBeGreaterThanOrEqual(0);
      return plain([b[i + 1]]);
    };
    const n = sec7(LEGAL_DOCS["/privacy"]);
    expect(n).toContain("꼭 갈 곳");
    expect(n).toContain("입력한 검색어와 고른 장소 정보가 이용자 브라우저에서 Google Maps Platform으로 직접 전달됩니다");
    expect(n).toContain("운영자는 이 창에 입력한 검색어를 받지 않고");
    expect(n).toContain("처리할 때만 쓰며 저장하지 않습니다");
    expect(n).toContain("서비스에 등록된 장소와 같으면 그 장소는 추천 결과(추천 기록)에 장소 ID로 남습니다");
    const o = sec7(LEGAL_PREV_DOCS["/privacy"]);
    expect(o).not.toContain("검색어");
    expect(o).not.toContain("꼭 갈 곳");
    expect(o).toContain("운영자는 이 정보를 받지 않습니다.");
  });
});
