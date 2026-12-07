import { importLibrary, setOptions } from "@googlemaps/js-api-loader";
import type { LatLng, Place } from "./contract";
import type { LegPath } from "./timeline";

export interface MapRenderer {
  addPlace(p: Place): void;
  removePlace(id: string): void;
  /** 동선: 핀 번호를 방문 순서로 바꾸고, 출발 지점 핀과 구간 선(도보 실선·전철 추정 점선 + "추정" 표시)을 그린다. */
  showRoute(paths: LegPath[], order: string[], start: LatLng): void;
  clear(): void;
}

const WALK_COLOR = "#1a73e8";
const TRANSIT_COLOR = "#e8710a";

function estimateLabel(): HTMLElement {
  const el = document.createElement("span");
  el.textContent = "추정";
  el.style.cssText = `padding:1px 6px;border-radius:4px;background:#fff;border:1px solid ${TRANSIT_COLOR};`
    + `color:${TRANSIT_COLOR};font:600 11px system-ui,sans-serif;`;
  return el;
}

/** 구글 지도 JS API를 직접 쓰는 지도 그리기(D-017: Vue·React가 같이 씀). Advanced Marker는 Map ID가 필요하다. */
export async function createMapRenderer(
  el: HTMLElement,
  opts: {
    apiKey: string; mapId: string; center: google.maps.LatLngLiteral; zoom?: number;
    onAuthFailure?: () => void; // 키·리퍼러 문제는 importLibrary가 실패하지 않고 이 전역 콜백만 불린다
  },
): Promise<MapRenderer> {
  if (opts.onAuthFailure) (window as unknown as { gm_authFailure: () => void }).gm_authFailure = opts.onAuthFailure;
  setOptions({ key: opts.apiKey, v: "weekly", language: "ko", region: "JP" });
  const [{ Map: GoogleMap, Polyline }, { AdvancedMarkerElement, PinElement }, { LatLngBounds }] = await Promise.all([
    importLibrary("maps"),
    importLibrary("marker"),
    importLibrary("core"),
  ]);
  const map = new GoogleMap(el, { center: opts.center, zoom: opts.zoom ?? 13, mapId: opts.mapId });
  let markers = new Map<string, { marker: google.maps.marker.AdvancedMarkerElement; pin: google.maps.marker.PinElement }>();
  let lines: google.maps.Polyline[] = [];
  let routeMarkers: google.maps.marker.AdvancedMarkerElement[] = []; // 출발 핀·"추정" 표시
  let added = 0; // route 전 핀 번호는 도착 순서

  function clearRoute() {
    lines.forEach((l) => l.setMap(null));
    routeMarkers.forEach((m) => (m.map = null));
    lines = [];
    routeMarkers = [];
  }

  return {
    addPlace(p) {
      const pin = new PinElement({ glyphText: String(++added) });
      markers.set(p.id, {
        pin,
        marker: new AdvancedMarkerElement({ map, position: { lat: p.lat, lng: p.lng }, title: p.name_ko, content: pin }),
      });
    },
    removePlace(id) {
      const m = markers.get(id);
      if (m) m.marker.map = null;
      markers.delete(id);
    },
    showRoute(paths, order, start) {
      clearRoute();
      order.forEach((id, i) => {
        const m = markers.get(id);
        if (m) m.pin.glyphText = String(i + 1);
      });
      const bounds = new LatLngBounds(start);
      const startPin = new PinElement({ glyphText: "출발", background: "#202124", borderColor: "#202124", glyphColor: "#fff" });
      routeMarkers.push(new AdvancedMarkerElement({ map, position: start, title: "출발 지점", content: startPin }));
      for (const p of paths) {
        p.path.forEach((pt) => bounds.extend(pt));
        lines.push(p.dashed
          ? new Polyline({
            map, path: p.path, strokeOpacity: 0,
            icons: [{ icon: { path: "M 0,-1 0,1", strokeOpacity: 1, strokeColor: TRANSIT_COLOR, scale: 3 }, offset: "0", repeat: "14px" }],
          })
          : new Polyline({ map, path: p.path, strokeColor: WALK_COLOR, strokeOpacity: 0.85, strokeWeight: 4 }));
        if (p.estimated) {
          const mid = p.path[Math.floor((p.path.length - 1) / 2)];
          const end = p.path[Math.ceil((p.path.length - 1) / 2)];
          routeMarkers.push(new AdvancedMarkerElement({
            map, position: { lat: (mid.lat + end.lat) / 2, lng: (mid.lng + end.lng) / 2 }, content: estimateLabel(),
          }));
        }
      }
      markers.forEach(({ marker }) => marker.position && bounds.extend(marker.position));
      map.fitBounds(bounds, 48);
    },
    clear() {
      markers.forEach(({ marker }) => (marker.map = null));
      markers = new Map();
      clearRoute();
      added = 0;
    },
  };
}
