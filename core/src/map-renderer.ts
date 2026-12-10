import { importLibrary } from "@googlemaps/js-api-loader";
import { configureGoogleMaps, onGoogleAuthFailure } from "./google-loader";
import type { LatLng, Place } from "./contract";
import type { LegPath } from "./timeline";
import { color, font, motion } from "./design-tokens";
import { easeOf, fitCamera, lerpCamera, type Camera } from "./map-zoom";
import { START_COLOR, START_LABEL, TRANSIT_COLOR, WALK_COLOR, type MapFocus } from "./static-map";

/** [전체] 지도(P5)에서 한 날을 그리는 데 필요한 값: 방문 순서의 장소·구간 선·출발점, 날짜 색. */
export interface DayDraw {
  day: number;
  color: string;
  places: Place[];
  paths: LegPath[];
  start: LatLng | null;
  startName?: string;
}

export interface MapRenderer {
  addPlace(p: Place): void;
  removePlace(id: string): void;
  /** 동선: 핀 번호를 방문 순서로 바꾸고, 출발 지점 핀(start가 있을 때만, 말풍선 "{이름} 출발")과 구간 선(도보 실선·전철 추정 점선 + "추정" 표시)을 그린다. */
  showRoute(paths: LegPath[], order: string[], start: LatLng | null, startName?: string): void;
  /** [전체] 지도(P5): 모든 날의 핀(날마다 ①부터, 핀 이름 "{d}일차 {n}번 {이름}")·선·출발 핀을 날짜별 색으로 한꺼번에 그린다(다시 불러오지 않고 핀·선만 교체). */
  showAll(days: DayDraw[]): void;
  /** 카드 강조: 구간이면 다른 선을 연하게 하고 그 선에 맞춰 확대, 장소면 그 위치로 이동, null이면 원래 색·전체 보기. */
  focus(f: MapFocus | null): void;
  /** 보정 패널이 지도 오른쪽을 가린 폭(px). 구간 확대가 가려지지 않은 왼쪽에 맞춰진다. 0이면 가림 없음. */
  setInsetRight?(px: number): void;
  /** 루트 전체 보기(showRoute가 맞춘 시점)로 돌아간다. 강조는 그대로. */
  resetView(): void;
  clear(): void;
}

const FADED = 0.2;
const LINE = 5, LINE_ON = 7; // 노선도형 굵은 선(V6), 강조한 구간은 더 굵게

/** 노선도형 핀(V6, D-048 ⑫): 정거장 = 흰 원 + 파란 테두리·파란 번호, 출발 = 검은 사각 "출발". 가운데가 좌표에 오게 내린다. */
function pinEl(label: string, start = false, tone: string = WALK_COLOR): HTMLElement {
  const el = document.createElement("span");
  el.textContent = label;
  el.style.cssText = (start
    ? `padding:3px 6px;border-radius:5px;background:${START_COLOR};color:${color.onDark};`
    : `width:28px;height:28px;border-radius:50%;background:${color.bg};border:3px solid ${tone};color:${tone};`)
    + `display:flex;align-items:center;justify-content:center;box-sizing:border-box;transform:translateY(50%);`
    + `font:800 ${start ? 12 : 13}px ${font.family};`;
  return el;
}
const dashIcon = (opacity: number, tone: string = TRANSIT_COLOR) =>
  [{ icon: { path: "M 0,-1 0,1", strokeOpacity: opacity, strokeColor: tone, scale: 4 }, offset: "0", repeat: "14px" }];

function estimateLabel(): HTMLElement {
  const el = document.createElement("span");
  el.textContent = "추정";
  el.style.cssText = `padding:1px 6px;border-radius:999px;background:${color.bg};border:1px solid ${TRANSIT_COLOR};`
    + `color:${color.estText};font:600 12px ${font.family};`;
  return el;
}

/** 구글 지도 JS API를 직접 쓰는 지도 그리기(D-017: Vue·React가 같이 씀). Advanced Marker는 Map ID가 필요하다. */
export async function createMapRenderer(
  el: HTMLElement,
  opts: {
    apiKey: string; mapId: string; center: google.maps.LatLngLiteral; zoom?: number;
    onAuthFailure?: () => void; // 키·리퍼러 문제는 importLibrary가 실패하지 않고 이 전역 콜백만 불린다
    onMoved?: (moved: boolean) => void; // 지도가 멈출 때마다: 전체 보기에서 벗어났는지(위치 초기화 버튼용)
    onPick?: (placeId: string, day?: number) => void; // 장소 번호 핀을 누르면(마우스·키보드, gmpClickable) — 카드를 누른 것과 같게. [전체] 지도 핀은 일차(day)도 넘긴다
  },
): Promise<MapRenderer> {
  if (opts.onAuthFailure) onGoogleAuthFailure(opts.onAuthFailure);
  configureGoogleMaps(opts.apiKey);
  const [{ Map: GoogleMap, Polyline }, { AdvancedMarkerElement }, { LatLngBounds }] = await Promise.all([
    importLibrary("maps"),
    importLibrary("marker"),
    importLibrary("core"),
  ]);
  // 스트리트뷰 버튼(기본 오른쪽 아래)은 화면의 지도 전환 버튼과 겹쳐 끈다(따로 과금되는 기능이기도 함)
  const map = new GoogleMap(el, { center: opts.center, zoom: opts.zoom ?? 13, mapId: opts.mapId, streetViewControl: false });
  let markers = new Map<string, { marker: google.maps.marker.AdvancedMarkerElement; pin: HTMLElement; name: string }>();
  let lines: { to: string; dashed: boolean; path: google.maps.LatLngLiteral[]; line: google.maps.Polyline; tone?: string }[] = [];
  let home: google.maps.LatLngBounds | undefined; // 루트 전체 보기 범위
  let homePts: google.maps.LatLngLiteral[] = []; // 같은 범위의 점들(틀 크기가 바뀌어도 전체 보기 시점을 다시 계산하려고)
  let homeCam: { zoom: number; lat: number; lng: number } | undefined;
  let capture = false; // 다음 멈춤의 시점을 전체 보기로 기억
  let queued: MapFocus | undefined; // 전체 보기를 기억하기 전에 온 강조(상세 지도를 열 때)는 기억한 뒤 적용

  function goHome(animate = false) {
    if (!home) return;
    if (animate && !capture) { // 지금 틀 크기로 전체 보기 시점을 다시 계산해 곧장(옛 homeCam은 창 크기·방향이 바뀌면 틀림). 새 전체 보기가 확정되는 중이면 아님
      const to = fitCamera(homePts, el.clientWidth, el.clientHeight, 48, maxZoom());
      if (to && fly(to, () => { homeCam = to; capture = true; })) return; // 도착 뒤 멈춤(idle)에서 실제 시점을 다시 기억
    }
    stopFly(); // 새 루트·날짜를 맞출 때 옛 움직임이 덮어쓰지 않게
    capture = true;
    map.fitBounds(home, 48);
  }
  // 카드 이동 애니메이션(M4): 구글 지도 JS는 줌을 움직여 주지 않아(panTo 뒤 setZoom은 바로 뛴다) 시점을 프레임마다 직접 옮긴다.
  let raf: number | undefined;
  let flying = false;
  function stopFly() { if (raf !== undefined) globalThis.cancelAnimationFrame?.(raf); raf = undefined; flying = false; }
  const ease = easeOf(motion.easing);
  const maxZoom = () => (map.get?.("maxZoom") as number | undefined) ?? 22;
  /** 지금 시점에서 to까지 motion.focus 동안 motion.easing으로 옮긴다(done: 도착 때 한 번). 못 하면(reduced-motion·API 없음) false → 호출자가 바로 옮긴다. */
  function fly(to: Camera | null, done?: () => void): boolean {
    stopFly();
    const c = map.getCenter(), z = map.getZoom();
    const dur = parseFloat(motion.focus);
    if (!to || !c || z === undefined || !(dur > 0) || typeof map.moveCamera !== "function" || typeof globalThis.requestAnimationFrame !== "function"
      || (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches)) return false;
    const from: Camera = { lat: c.lat(), lng: c.lng(), zoom: z };
    let t0: number | undefined;
    flying = true;
    const step = (now: number) => {
      t0 ??= now;
      const t = Math.min(1, (now - t0) / dur), k = t < 1 ? ease(t) : 1;
      const cam = lerpCamera(from, to, k);
      map.moveCamera({ center: { lat: cam.lat, lng: cam.lng }, zoom: cam.zoom });
      if (t < 1) raf = globalThis.requestAnimationFrame(step); else { stopFly(); done?.(); }
    };
    raf = globalThis.requestAnimationFrame(step);
    return true;
  }
  const lat = (p: google.maps.LatLng | google.maps.LatLngLiteral) => (typeof p.lat === "function" ? p.lat() : p.lat);
  const lng = (p: google.maps.LatLng | google.maps.LatLngLiteral) => (typeof p.lng === "function" ? p.lng() : p.lng);
  // 손·키보드(방향키·+/−)로 만지면 움직임을 멈추고, 그 뒤 멈춤을 전체 보기로 잘못 기억하지 않게 한다
  for (const e of ["wheel", "pointerdown", "dblclick", "touchstart", "keydown"]) el.addEventListener?.(e, () => { stopFly(); capture = false; }, { passive: true });
  map.addListener("dragstart", () => { stopFly(); capture = false; }); // fitBounds가 안 움직여 idle이 없었으면, 손으로 옮긴 곳을 전체 보기로 잘못 기억하지 않게
  map.addListener("idle", () => {
    if (flying) return; // 움직이는 중의 멈춤은 무시, 끝난 뒤 멈춤에서 처리
    const c = map.getCenter(), zoom = map.getZoom();
    if (!c || zoom === undefined) return;
    if (capture) { homeCam = { zoom, lat: c.lat(), lng: c.lng() }; capture = false; }
    if (queued) { const f = queued; queued = undefined; applyFocus(f); return; }
    opts.onMoved?.(!!homeCam && (Math.abs(zoom - homeCam.zoom) > 1e-6
      || Math.abs(c.lat() - homeCam.lat) > 1e-7 || Math.abs(c.lng() - homeCam.lng) > 1e-7));
  });
  let insetRight = 0; // 보정 패널이 오른쪽을 가린 폭(px)
  let routeMarkers: google.maps.marker.AdvancedMarkerElement[] = []; // 출발 핀·"추정" 표시
  let added = 0; // route 전 핀 번호는 도착 순서

  function clearRoute() {
    lines.forEach((l) => l.line.setMap(null));
    routeMarkers.forEach((m) => (m.map = null));
    lines = [];
    routeMarkers = [];
  }

  function applyFocus(f: MapFocus | null) {
    const leg = f?.kind === "leg" ? lines.find((l) => l.to === f.to) : undefined;
    for (const l of lines) {
      const on = !leg || l === leg;
      l.line.setOptions(l.dashed ? { icons: dashIcon(on ? 1 : FADED, l.tone) }
        : { strokeOpacity: on ? 0.85 : FADED, strokeWeight: leg && on ? LINE_ON : LINE });
    }
    if (leg) {
      const b = new LatLngBounds();
      leg.path.forEach((pt) => b.extend(pt));
      if (!fly(fitCamera(leg.path, el.clientWidth, el.clientHeight, 80, maxZoom(), insetRight))) map.fitBounds(b, insetRight > 0 ? { top: 80, bottom: 80, left: 80, right: 80 + insetRight } : 80);
    } else if (f?.kind === "place") {
      const pos = markers.get(f.id)?.marker.position;
      if (pos && !fly({ lat: lat(pos), lng: lng(pos), zoom: Math.max(map.getZoom() ?? 0, 16) })) { map.panTo(pos); map.setZoom(Math.max(map.getZoom() ?? 0, 16)); }
    } else goHome(true);
  }

  return {
    addPlace(p) {
      const n = String(++added);
      const pin = pinEl(n);
      const marker = new AdvancedMarkerElement({
        map, position: { lat: p.lat, lng: p.lng }, title: `${n}번 ${p.name_ko}`, content: pin, gmpClickable: !!opts.onPick,
      });
      if (opts.onPick) marker.addEventListener("gmp-click", () => opts.onPick!(p.id));
      markers.set(p.id, { pin, name: p.name_ko, marker });
    },
    removePlace(id) {
      const m = markers.get(id);
      if (m) m.marker.map = null;
      markers.delete(id);
    },
    showRoute(paths, order, start, startName) {
      clearRoute();
      order.forEach((id, i) => {
        const m = markers.get(id);
        if (m) { m.pin.textContent = String(i + 1); m.marker.title = `${i + 1}번 ${m.name}`; }
      });
      const bounds = new LatLngBounds(), pts: google.maps.LatLngLiteral[] = [];
      const ext = (pt: google.maps.LatLngLiteral) => { bounds.extend(pt); pts.push(pt); };
      if (start) {
        ext(start);
        routeMarkers.push(new AdvancedMarkerElement({
          map, position: start, title: startName ? `${startName} 출발` : "출발 지점", content: pinEl(START_LABEL, true),
        }));
      }
      for (const p of paths) {
        p.path.forEach((pt) => ext(pt));
        // 보정한 구간(결과.md 5-1-7)은 점선 그대로 색만 파랑
        const tone = p.corrected ? WALK_COLOR : undefined;
        lines.push({ to: p.to, dashed: p.dashed, path: p.path, tone, line: p.dashed
          ? new Polyline({ map, path: p.path, strokeOpacity: 0, icons: dashIcon(1, tone) })
          : new Polyline({ map, path: p.path, strokeColor: WALK_COLOR, strokeOpacity: 0.85, strokeWeight: LINE }) });
        if (p.estimated) {
          const mid = p.path[Math.floor((p.path.length - 1) / 2)];
          const end = p.path[Math.ceil((p.path.length - 1) / 2)];
          routeMarkers.push(new AdvancedMarkerElement({
            map, position: { lat: (mid.lat + end.lat) / 2, lng: (mid.lng + end.lng) / 2 }, content: estimateLabel(),
          }));
        }
      }
      markers.forEach(({ marker }) => marker.position && ext({ lat: lat(marker.position), lng: lng(marker.position) }));
      home = bounds; homePts = pts;
      goHome();
    },
    showAll(days) {
      clearRoute();
      markers.forEach(({ marker }) => (marker.map = null));
      markers = new Map();
      const bounds = new LatLngBounds(), pts: google.maps.LatLngLiteral[] = [];
      const ext = (pt: google.maps.LatLngLiteral) => { bounds.extend(pt); pts.push(pt); };
      for (const d of days) {
        if (d.start) {
          ext(d.start);
          routeMarkers.push(new AdvancedMarkerElement({
            map, position: d.start, title: d.startName ? `${d.day}일차 ${d.startName} 출발` : `${d.day}일차 출발 지점`, content: pinEl(START_LABEL, true),
          }));
        }
        for (const p of d.paths) {
          p.path.forEach((pt) => ext(pt));
          lines.push({ to: p.to, dashed: p.dashed, path: p.path, tone: d.color, line: p.dashed
            ? new Polyline({ map, path: p.path, strokeOpacity: 0, icons: dashIcon(1, d.color) })
            : new Polyline({ map, path: p.path, strokeColor: d.color, strokeOpacity: 0.85, strokeWeight: LINE }) });
        }
        d.places.forEach((p, i) => {
          const n = String(i + 1);
          const pin = pinEl(n, false, d.color);
          const marker = new AdvancedMarkerElement({
            map, position: { lat: p.lat, lng: p.lng }, title: `${d.day}일차 ${n}번 ${p.name_ko}`, content: pin, gmpClickable: !!opts.onPick,
          });
          if (opts.onPick) marker.addEventListener("gmp-click", () => opts.onPick!(p.id, d.day));
          markers.set(p.id, { pin, name: p.name_ko, marker });
          ext({ lat: p.lat, lng: p.lng });
        });
      }
      home = bounds; homePts = pts;
      goHome();
    },
    focus(f) {
      queued = capture && f ? f : undefined;
      if (!queued) applyFocus(f);
    },
    setInsetRight(px) { insetRight = Math.max(0, px || 0); },
    resetView: () => goHome(true),
    clear() {
      stopFly();
      markers.forEach(({ marker }) => (marker.map = null));
      markers = new Map();
      clearRoute();
      home = undefined;
      homePts = [];
      homeCam = undefined;
      queued = undefined;
      added = 0;
    },
  };

}
