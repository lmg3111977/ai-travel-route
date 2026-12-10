import { setOptions } from "@googlemaps/js-api-loader";

let configured = false;
/** 구글 지도 JS 로더 설정은 한 번만(결과 상세 지도와 지도 고르기 창이 같은 키·언어를 쓴다). */
export function configureGoogleMaps(apiKey: string): void {
  if (configured) return;
  configured = true;
  setOptions({ key: apiKey, v: "weekly", language: "ko", region: "JP" });
}
