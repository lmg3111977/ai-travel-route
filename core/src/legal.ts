/// <reference path="./raw.d.ts" />
/**
 * L5 법률 문서 게시본(2026-12-09). 문구의 정본은 `legal/privacy.md`·`legal/terms.md`와 아래 DISCLAIMER이고,
 * `설계/참고자료/L5_법률문서_초안.md`의 게시본 절은 이 파일들과 글자까지 같아야 한다(고치면 둘 다 고침).
 * `?raw`는 Vite·vitest가 글 그대로 넣는다(web-vue·web-react 모두 Vite). 마크다운은 여기서 쓰는 만큼만 읽는다: `#` 제목, `##` 소제목, `- ` 목록, `|` 표, 빈 줄로 나눈 문단, `**굵게**`, `[글](주소)`.
 */
import privacyMd from "./legal/privacy.md?raw";
import privacyPrevMd from "./legal/privacy_2026-12-09.md?raw";
import termsMd from "./legal/terms.md?raw";
import termsPrevMd from "./legal/terms_2026-12-09.md?raw";

/** 새 약관·새 방침 시행일(Asia/Seoul). 배포가 늦어져 7일 고지가 모자라면 이 값 하나만 고친다(문구의 {시행일}·화면 고지가 따라감). */
export const LEGAL_EFFECTIVE_DATE = "2026-12-18";
/** 이전판(지금 유효한 판)의 시행일. 이전판 파일 `legal/*_2026-12-09.md`는 고치지 않는다. */
export const LEGAL_PREV_DATE = "2026-12-09";

const KST_MS = 9 * 60 * 60 * 1000; // 서울은 일광절약시간이 없어 고정 +9시간
/** 브라우저 시간대와 상관없이 서울 기준 날짜 `YYYY-MM-DD`. */
export const seoulDate = (now: Date): string => new Date(now.getTime() + KST_MS).toISOString().slice(0, 10);
/** 시행일 전(서울 날짜가 시행일보다 앞) = "notice": 이전판이 유효하고 변경을 알림. 시행일부터 = "effective". */
export const legalPhase = (now: Date): "notice" | "effective" => (seoulDate(now) < LEGAL_EFFECTIVE_DATE ? "notice" : "effective");
const md = (iso: string) => `${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일`;
/** `2026-12-18` → `12월 18일` */
export const monthDay = md;
/** `2026-12-09` → `2026년 12월 9일` */
export const longDate = (iso: string) => `${iso.slice(0, 4)}년 ${md(iso)}`;
/** 화면 아래 링크 옆 꼬리표. 시행일 전에만 `(12월 18일 변경)`, 시행일부터는 빈 글. */
export const legalChangeTag = (now: Date): string => (legalPhase(now) === "notice" ? `(${md(LEGAL_EFFECTIVE_DATE)} 변경)` : "");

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

const withDate = (src: string) => src.replaceAll("{시행일}", longDate(LEGAL_EFFECTIVE_DATE));
/** 새 판(시행일부터 본문). 이전판은 LEGAL_PREV_DOCS. */
export const LEGAL_DOCS = {
  "/privacy": parseLegal(withDate(privacyMd)),
  "/terms": parseLegal(withDate(termsMd)),
} as const;
export type LegalPath = keyof typeof LEGAL_DOCS;
/** 이전판(2026년 12월 9일판 원문 그대로). 시행일 전에는 이쪽이 본문, 시행일부터는 맨 아래 링크로 공개. */
export const LEGAL_PREV_DOCS: Record<LegalPath, Block[]> = {
  "/privacy": parseLegal(privacyPrevMd),
  "/terms": parseLegal(termsPrevMd),
};
/** 바뀌는 내용 요약(안내 상자에 보임). 새 판의 실제 차이와 맞아야 한다(테스트가 따옴표 안 낱말이 새 판·이전판 중 어디에 있어야 하는지 확인). */
export const LEGAL_CHANGES: Record<LegalPath, string[]> = {
  "/terms": [
    "제2조: 서비스 소개에서 \"일본 오사카 당일\"을 빼고 \"여행 루트\"로 씁니다.",
    "제4조: \"전철 시간\"을 \"대중교통 시간\"으로 바꿉니다.",
    "부칙: 개정 이력을 적습니다.",
  ],
  "/privacy": [
    "1절: 결과에 남기는 의견에 \"별점이 3점 이하일 때 적은 글(선택, 최대 500자)\"을 더합니다.",
    "7절: '꼭 갈 곳' 지도에서 고르기 창의 \"검색어와 고른 장소\"가 이용자 브라우저에서 Google로 직접 전달된다는 내용을 더합니다.",
    "13절: 개정 이력을 적습니다.",
  ],
};
/** 처음 보여 줄 판: 시행일 전에는 지금 유효한 이전판, 시행일부터는 새 판. */
export const defaultLegalVersion = (now: Date): "prev" | "new" => (legalPhase(now) === "notice" ? "prev" : "new");
