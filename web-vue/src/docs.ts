/** 글만 있는 문서(출처·방침·약관)의 경로·제목과, 링크 클릭을 팝업으로 돌릴지 판단(2026-12-09 바닥 링크 팝업). */
import { LEGAL_DOCS, type LegalPath } from "@ai-travel/core";

export type DocPath = LegalPath | "/attributions";
// 탭 제목(감사 A29)과 팝업 이름에 같이 쓴다
export const DOC_TITLE: Record<DocPath, string> = { "/privacy": "개인정보처리방침", "/terms": "이용약관", "/attributions": "출처·라이선스" };

export const isDocPath = (p: string): p is DocPath => p === "/attributions" || Object.hasOwn(LEGAL_DOCS, p);

/** 문서 링크를 그냥 누른 것이면 그 경로, 아니면 null(Ctrl·Shift·가운데 클릭·새 창 링크는 브라우저 기본 동작 그대로). */
export function docLinkPath(e: MouseEvent): DocPath | null {
  if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return null;
  const a = (e.target as Element | null)?.closest?.("a");
  const href = a?.getAttribute("href") ?? "";
  return a && !a.target && isDocPath(href) ? href : null;
}
