import type { LatLng } from "./contract";
import type { RouteState } from "./route-state";

/** 경로선 색(D-044: 라이브·정적 지도 공통). 정적 지도 URL은 CSS 변수를 못 써서 여기 둔다. */
export const WALK_COLOR = "#1a73e8";
export const TRANSIT_COLOR = "#e8710a";
const START_COLOR = "#202124";

/** Maps Static API URL 길이 상한(공식 문서). */
export const STATIC_MAP_MAX_URL = 16384;

const hex = (c: string) => `0x${c.slice(1)}`;
const pt = (p: LatLng) => `${+p.lat.toFixed(5)},${+p.lng.toFixed(5)}`;

/**
 * 결과 화면 기본 지도(D-044 ①): 구글 Maps Static API 이미지 주소.
 * 출발 S·방문 순서 1~7 핀, 지점 사이 직선(도보 파랑, `transit_est`만 주황), POI 숨김, map_id 없음, 서명 없이 브라우저 키.
 */
export function staticMapUrl(s: RouteState, start: LatLng, opts: { key: string }): string {
  const q = new URLSearchParams({ size: "640x640", scale: "2", language: "ko", region: "JP", style: "feature:poi|visibility:off" });
  q.append("markers", `color:${hex(START_COLOR)}|label:S|${pt(start)}`);
  s.places.forEach((p, i) => q.append("markers", `label:${i + 1}|${pt(p)}`));
  const pos = new Map<string, LatLng>(s.places.map((p) => [p.id, p]));
  pos.set("start", start);
  for (const l of s.legs) {
    const a = pos.get(l.from), b = pos.get(l.to);
    if (!a || !b) continue;
    const color = l.mode === "transit_est" ? TRANSIT_COLOR : WALK_COLOR;
    q.append("path", `color:${hex(color)}ff|weight:4|${pt(a)}|${pt(b)}`);
  }
  q.append("key", opts.key);
  return `https://maps.googleapis.com/maps/api/staticmap?${q}`;
}
