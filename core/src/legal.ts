/// <reference path="./raw.d.ts" />
/**
 * L5 법률 문서 게시본(2026-12-09). 문구의 정본은 `legal/privacy.md`·`legal/terms.md`와 아래 DISCLAIMER이고,
 * `설계/참고자료/L5_법률문서_초안.md`의 게시본 절은 이 파일들과 글자까지 같아야 한다(고치면 둘 다 고침).
 * `?raw`는 Vite·vitest가 글 그대로 넣는다(web-vue·web-react 모두 Vite). 마크다운은 여기서 쓰는 만큼만 읽는다: `#` 제목, `##` 소제목, `- ` 목록, `|` 표, 빈 줄로 나눈 문단, `**굵게**`, `[글](주소)`.
 */
import privacyMd from "./legal/privacy.md?raw";
import termsMd from "./legal/terms.md?raw";

export const DISCLAIMER = "추천과 소개는 AI가 만들어 틀릴 수 있어요. 방문 전 영업 여부와 경로를 직접 확인해 주세요.";

export type Inline = { t: "text" | "b"; v: string } | { t: "a"; v: string; href: string };
export type Block =
  | { t: "h1" | "h2" | "p"; inl: Inline[] }
  | { t: "ul"; items: Inline[][] }
  | { t: "table"; head: Inline[][]; rows: Inline[][][] };

export function parseInline(s: string): Inline[] {
  const out: Inline[] = [];
  let last = 0;
  for (const m of s.matchAll(/\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)\s]+)\)/g)) {
    if (m.index > last) out.push({ t: "text", v: s.slice(last, m.index) });
    out.push(m[1] !== undefined ? { t: "b", v: m[1] } : { t: "a", v: m[2], href: m[3] });
    last = m.index + m[0].length;
  }
  if (last < s.length) out.push({ t: "text", v: s.slice(last) });
  return out;
}

const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => parseInline(c.trim()));

export function parseLegal(md: string): Block[] {
  return md.replace(/\r\n/g, "\n").trim().split(/\n{2,}/).map((chunk): Block => {
    const lines = chunk.split("\n");
    if (chunk.startsWith("## ")) return { t: "h2", inl: parseInline(chunk.slice(3)) };
    if (chunk.startsWith("# ")) return { t: "h1", inl: parseInline(chunk.slice(2)) };
    if (lines.every((l) => l.startsWith("- "))) return { t: "ul", items: lines.map((l) => parseInline(l.slice(2))) };
    if (lines.length > 2 && lines.every((l) => l.startsWith("|"))) {
      return { t: "table", head: cells(lines[0]), rows: lines.slice(2).map(cells) };
    }
    return { t: "p", inl: parseInline(lines.join(" ")) };
  });
}

export const LEGAL_DOCS = {
  "/privacy": parseLegal(privacyMd),
  "/terms": parseLegal(termsMd),
} as const;
export type LegalPath = keyof typeof LEGAL_DOCS;
