import { importLibrary, setOptions } from "@googlemaps/js-api-loader";
import type { Place } from "./contract";

export interface MapRenderer {
  addPlace(p: Place): void;
  clear(): void;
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
  const [{ Map }, { AdvancedMarkerElement, PinElement }] = await Promise.all([
    importLibrary("maps"),
    importLibrary("marker"),
  ]);
  const map = new Map(el, { center: opts.center, zoom: opts.zoom ?? 13, mapId: opts.mapId });
  let markers: google.maps.marker.AdvancedMarkerElement[] = [];

  return {
    addPlace(p) {
      const pin = new PinElement({ glyphText: String(markers.length + 1) });
      markers.push(new AdvancedMarkerElement({
        map, position: { lat: p.lat, lng: p.lng }, title: p.name_ko, content: pin,
      }));
    },
    clear() {
      markers.forEach((m) => (m.map = null));
      markers = [];
    },
  };
}
