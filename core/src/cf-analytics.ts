/** L7 방문 분석(D-061): Cloudflare Web Analytics 수동 비콘. 쿠키를 쓰지 않는다.
 * 공식 FAQ(developers.cloudflare.com/web-analytics/faq, 2026-12-09 확인): 수동 삽입은 `type="module"`,
 * 토큰은 `data-cf-beacon='{"token": "…"}'`, 한 화면에 스니펫은 하나만. CSP는 script-src에 이 주소, connect-src에 cloudflareinsights.com. */
export const CF_BEACON_SRC = "https://static.cloudflareinsights.com/beacon.min.js";

type Doc = { createElement(tag: "script"): HTMLScriptElement; head: { appendChild(n: Node): unknown };
  querySelector(sel: string): unknown };

/** 토큰(공개 값)이 있으면 비콘 스크립트를 한 번만 넣는다. 비었으면 아무것도 넣지 않는다(로컬·토큰 등록 전). */
export function addCfBeacon(doc: Doc, token: string | undefined): boolean {
  const t = (token ?? "").trim();
  if (!t || doc.querySelector(`script[src="${CF_BEACON_SRC}"]`)) return false;
  const s = doc.createElement("script");
  s.type = "module";
  s.src = CF_BEACON_SRC;
  s.setAttribute("data-cf-beacon", JSON.stringify({ token: t }));
  doc.head.appendChild(s);
  return true;
}
