import { importLibrary } from "@googlemaps/js-api-loader";
import type { LatLng } from "./contract";
import { configureGoogleMaps, onGoogleAuthFailure } from "./google-loader";

/** 지도 창에서 고른 장소(구글 이름 그대로 — 화면 메모리에만 두고 어디에도 보관하지 않는다, D-083). */
export interface PickedPlace { name: string; lat: number; lng: number; google_place_id: string | null }
/** 검색 제안 한 줄(구글이 주는 이름·주소 줄). pick()을 부르면 그 장소의 이름·좌표를 가져온다. */
export interface PlaceSuggestion { main: string; secondary: string; pick: () => Promise<PickedPlace> }

export interface PlacePicker {
  /** 장소 제안(Places New 자동완성). 도시 중심 주변을 우선할 뿐 지역을 제한하지 않는다. 실패는 던진다. */
  search(query: string): Promise<PlaceSuggestion[]>;
  /** 핀을 꽂고 그 위치로 이동·확대. */
  show(p: Pick<PickedPlace, "lat" | "lng">): void;
  clearPin(): void;
  /** 지도 가운데를 옮긴다(도시를 바꿨을 때). */
  recenter(c: LatLng, zoom?: number): void;
  /** 자동완성 세션을 끝낸다(창을 닫을 때·지도 아이콘으로 고른 뒤). 다음 검색은 새 토큰. */
  endSession(): void;
  /** 인증 실패 처리기를 해제한다(창이 없어질 때). */
  destroy(): void;
}

/** 장소 요청이 쿼터 초과로 실패했는지(키·허용 주소 문제처럼 다시 해도 같으므로 창이 "쓸 수 없음"으로 바뀐다). */
export function isQuotaError(e: unknown): boolean {
  if (!e || typeof e !== "object") return false;
  const x = e as { status?: unknown; code?: unknown; message?: unknown };
  if (x.status === 429 || x.code === 429) return true;
  const t = `${String(x.status ?? "")} ${String(x.code ?? "")} ${String(x.message ?? "")}`;
  return /RESOURCE_EXHAUSTED|OVER_QUERY_LIMIT|quota/i.test(t);
}

const BIAS_RADIUS_M = 30000;
const PICK_ZOOM = 16;

/** 지도에서 꼭 갈 곳 고르기 창의 구글 지도·장소 검색(D-081). 지도·장소 코드는 이 함수를 처음 부를 때만 불러온다(첫 화면 로드 0).
 * 장소 아이콘을 누르면 구글 기본 정보창은 열지 않고(stop) onPlaceClick에 정보를 가져오는 함수를 넘긴다. */
export async function createPlacePicker(
  el: HTMLElement,
  opts: {
    apiKey: string; mapId: string; center: LatLng; zoom?: number;
    onAuthFailure?: () => void;
    onPlaceClick?: (load: () => Promise<PickedPlace>) => void;
  },
): Promise<PlacePicker> {
  const offAuth = opts.onAuthFailure ? onGoogleAuthFailure(opts.onAuthFailure) : undefined;
  configureGoogleMaps(opts.apiKey);
  const [{ Map: GoogleMap }, { AdvancedMarkerElement }, { Place, AutocompleteSuggestion, AutocompleteSessionToken }] = await Promise.all([
    importLibrary("maps"), importLibrary("marker"), importLibrary("places"),
  ]);
  const map = new GoogleMap(el, { center: opts.center, zoom: opts.zoom ?? 12, mapId: opts.mapId, streetViewControl: false, clickableIcons: true });
  let pin: google.maps.marker.AdvancedMarkerElement | undefined;
  let center = opts.center;
  let token: google.maps.places.AutocompleteSessionToken | undefined;

  function read(place: google.maps.places.Place): PickedPlace {
    const name = place.displayName, loc = place.location;
    if (!name || !loc) throw new Error("place without name or location");
    return { name, lat: loc.lat(), lng: loc.lng(), google_place_id: place.id || null };
  }
  const fields = ["displayName", "location", "id"];

  map.addListener("click", (e: google.maps.MapMouseEvent | google.maps.IconMouseEvent) => {
    const placeId = (e as google.maps.IconMouseEvent).placeId;
    if (!placeId) return; // 빈 곳은 아무 일 없음
    e.stop(); // 구글 기본 정보창 대신 우리 창이 받는다
    opts.onPlaceClick?.(async () => {
      const place = new Place({ id: placeId, requestedLanguage: "ko" });
      await place.fetchFields({ fields });
      token = undefined; // 고르면 자동완성 세션이 끝난다
      return read(place);
    });
  });

  return {
    async search(query) {
      token ??= new AutocompleteSessionToken();
      const { suggestions } = await AutocompleteSuggestion.fetchAutocompleteSuggestions({
        input: query, language: "ko", sessionToken: token,
        locationBias: { center, radius: BIAS_RADIUS_M },
      });
      return suggestions.flatMap((s) => {
        const pr = s.placePrediction;
        if (!pr) return [];
        return [{
          main: pr.mainText?.text ?? pr.text.text,
          secondary: pr.secondaryText?.text ?? "",
          pick: async () => {
            const place = pr.toPlace();
            await place.fetchFields({ fields });
            token = undefined; // 고르면 자동완성 세션이 끝난다(다음 검색은 새 토큰)
            return read(place);
          },
        }];
      });
    },
    show(p) {
      const position = { lat: p.lat, lng: p.lng };
      if (pin) pin.position = position; else pin = new AdvancedMarkerElement({ map, position });
      map.panTo(position);
      map.setZoom(PICK_ZOOM);
    },
    clearPin() {
      if (pin) pin.map = null;
      pin = undefined;
    },
    endSession() { token = undefined; },
    destroy() { offAuth?.(); },
    recenter(c, zoom) {
      center = c;
      map.setCenter(c);
      if (zoom !== undefined) map.setZoom(zoom);
    },
  };
}
