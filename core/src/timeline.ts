import type { LatLng, Leg, Place } from "./contract";
import type { Intro, RouteState } from "./route-state";

/** 결과 화면 순서표 한 줄(D-017: Vue·React가 같이 쓰는 순수 함수). 시각·체류는 없다(D-071 ⑩). */
export type TimelineRow =
  | { kind: "start" }
  | { kind: "leg"; leg: Leg }
  | { kind: "stop"; index: number; place: Place; intro?: Intro };

/** route 이벤트가 온 뒤의 상태 → (출발 →) 이동 → 장소 → 이동 → … (route 전에는 빈 배열).
 * 출발 줄은 서버가 출발점(s.start)을 보냈을 때만. 없으면 첫 장소가 1번으로 맨 앞에 온다(첫 구간이 "start"에서 시작하지 않을 때). */
export function buildTimeline(s: RouteState): TimelineRow[] {
  if (!s.legs.length) return [];
  const byId = new Map(s.places.map((p) => [p.id, p]));
  const rows: TimelineRow[] = s.start ? [{ kind: "start" }] : [];
  let index = 0;
  const first = byId.get(s.legs[0].from);
  if (first && s.legs[0].from !== "start") rows.push({ kind: "stop", index: ++index, place: first, intro: s.intros[first.id] });
  for (const leg of s.legs) {
    const place = byId.get(leg.to);
    if (!place) continue;
    rows.push({ kind: "leg", leg });
    rows.push({ kind: "stop", index: ++index, place, intro: s.intros[place.id] });
  }
  return rows;
}

/** 구글 Encoded Polyline(정밀도 1e-5) → 좌표. 지도 라이브러리(geometry) 없이 디코딩한다. */
export function decodePolyline(s: string): LatLng[] {
  const out: LatLng[] = [];
  let i = 0, lat = 0, lng = 0;
  while (i < s.length) {
    const vals: number[] = [];
    for (let k = 0; k < 2; k++) {
      let shift = 0, result = 0, b: number;
      do {
        b = s.charCodeAt(i++) - 63;
        result |= (b & 0x1f) << shift;
        shift += 5;
      } while (b >= 0x20);
      vals.push(result & 1 ? ~(result >> 1) : result >> 1);
    }
    lat += vals[0];
    lng += vals[1];
    out.push({ lat: lat / 1e5, lng: lng / 1e5 });
  }
  return out;
}

export interface LegPath {
  to: string;
  path: LatLng[];
  dashed: boolean;    // 전철 추정 = 점선(4_설계 결과 화면)
  estimated: boolean; // "추정" 배지
  corrected?: boolean; // 사용자가 실제 정보로 보정한 구간(결과.md 5-1-7): 점선 모양은 그대로, 색만 추정 주황 → 파랑
}

/** 구간 → 지도 선. 도보 폴리라인은 그대로 실선, 도보 실패(폴리라인 없음)는 직선 실선, 전철 추정은 직선 점선.
 * corrected(선택): 보정한 구간이면 true — 그 구간은 estimated를 끄고 corrected를 켠다(글에서 좌표를 못 얻어 선 모양은 직선 점선 그대로). */
export function legPaths(legs: Leg[], places: Place[], start: LatLng | null, corrected?: (leg: Leg) => boolean): LegPath[] {
  const pos = new Map<string, LatLng>(places.map((p) => [p.id, { lat: p.lat, lng: p.lng }]));
  if (start) pos.set("start", start);
  const out: LegPath[] = [];
  for (const leg of legs) {
    const a = pos.get(leg.from), b = pos.get(leg.to);
    if (!a || !b) continue;
    const path = leg.mode === "walk" && leg.polyline ? decodePolyline(leg.polyline) : [a, b];
    const fixed = !!corrected?.(leg);
    out.push({ to: leg.to, path, dashed: leg.mode === "transit_est", estimated: leg.estimated && !fixed, ...(fixed ? { corrected: true } : {}) });
  }
  return out;
}

/** "구글 지도에서 열기" 주소(place_id는 영구 저장 허용 값). */
export function placeMapsUrl(p: Place): string {
  const base = "https://www.google.com/maps/search/?api=1&query=";
  const coords = `${p.lat},${p.lng}`;
  // pl_custom_*(D-081)는 name_local이 빈 문자열이라 name_ko를 쓰고, 이름이 둘 다 없으면 좌표(빈 query 금지)
  const name = p.name_local.trim() || p.name_ko.trim() || coords;
  return p.google_place_id
    ? `${base}${encodeURIComponent(name)}&query_place_id=${encodeURIComponent(p.google_place_id)}`
    : `${base}${encodeURIComponent(coords)}`;
}
