import { setOptions } from "@googlemaps/js-api-loader";

const authHandlers = new Set<() => void>();
/** 구글은 키·허용 주소 문제를 전역 gm_authFailure 하나로만 알린다. 결과 지도와 지도 고르기 창이 서로 덮어쓰지 않게 처리기를 모아 한꺼번에 부른다. */
export function onGoogleAuthFailure(fn: () => void): () => void {
  authHandlers.add(fn);
  (window as unknown as { gm_authFailure: () => void }).gm_authFailure = () => authHandlers.forEach((h) => h());
  return () => { authHandlers.delete(fn); };
}

let configured = false;
/** 구글 지도 JS 로더 설정은 한 번만(결과 상세 지도와 지도 고르기 창이 같은 키·언어를 쓴다). */
export function configureGoogleMaps(apiKey: string): void {
  if (configured) return;
  configured = true;
  setOptions({ key: apiKey, v: "weekly", language: "ko", region: "JP" });
}
