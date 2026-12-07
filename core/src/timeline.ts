import type { LatLng, Leg, Place } from "./contract";
import type { Intro, RouteState } from "./route-state";

/** 결과 화면 타임라인 한 줄(D-017: Vue·React가 같이 쓰는 순수 함수). */
export type TimelineRow =
  | { kind: "start"; time: string }
  | { kind: "leg"; leg: Leg }
  | { kind: "stop"; index: number; place: Place; arrive: string; depart: string; stayMin: number; intro?: Intro };

/** route 이벤트가 온 뒤의 상태 → 출발 → 이동 → 장소 → 이동 → … (route 전에는 빈 배열). */
export function buildTimeline(s: RouteState, startTime: string): TimelineRow[] {
  if (!s.legs.length) return [];
  const byId = new Map(s.places.map((p) => [p.id, p]));
  const times = new Map(s.timeline.map((t) => [t.id, t]));
  const rows: TimelineRow[] = [{ kind: "start", time: startTime }];
  let index = 0;
  for (const leg of s.legs) {
    const place = byId.get(leg.to);
    const t = times.get(leg.to);
    if (!place || !t) continue;
    rows.push({ kind: "leg", leg });
    rows.push({ kind: "stop", index: ++index, place, arrive: t.arrive, depart: t.depart, stayMin: place.stay_min,
      intro: s.intros[place.id] });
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
}

/** 구간 → 지도 선. 도보 폴리라인은 그대로 실선, 도보 실패(폴리라인 없음)는 직선 실선, 전철 추정은 직선 점선. */
export function legPaths(legs: Leg[], places: Place[], start: LatLng): LegPath[] {
  const pos = new Map<string, LatLng>(places.map((p) => [p.id, { lat: p.lat, lng: p.lng }]));
  pos.set("start", start);
  const out: LegPath[] = [];
  for (const leg of legs) {
    const a = pos.get(leg.from), b = pos.get(leg.to);
    if (!a || !b) continue;
    const path = leg.mode === "walk" && leg.polyline ? decodePolyline(leg.polyline) : [a, b];
    out.push({ to: leg.to, path, dashed: leg.mode === "transit_est", estimated: leg.estimated });
  }
  return out;
}

/** "구글 지도에서 열기" 주소(place_id는 영구 저장 허용 값). */
export function placeMapsUrl(p: Place): string {
  const base = "https://www.google.com/maps/search/?api=1&query=";
  return p.google_place_id
    ? `${base}${encodeURIComponent(p.name_local)}&query_place_id=${encodeURIComponent(p.google_place_id)}`
    : `${base}${encodeURIComponent(`${p.lat},${p.lng}`)}`;
}
