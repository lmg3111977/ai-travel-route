import type { LatLng, Leg } from "./contract";
import { dayView, dayCount, type RouteState } from "./route-state";
import { color, dayColor } from "./design-tokens";
import { legPaths } from "./timeline";

/** 경로선·핀 색(D-044: 라이브·정적 지도 공통, 값은 디자인 토큰). 도보 파랑 실선·전철 추정 주황 점선·출발 검정. */
export const WALK_COLOR = color.route;
export const TRANSIT_COLOR = color.est;
export const START_COLOR = color.ink;
/** 출발 핀 글자(노선도형: 검은 사각 "출발", V6). */
export const START_LABEL = "출발";

/** 정적 지도 이미지 긴 변(논리 px, scale 2로 받아도 좌표는 이 값 기준)과 짧은 변의 최소. */
export const STATIC_SIZE = 640;
export const STATIC_MIN_SIDE = 240;
/** 지도 칸 크기(px). 0이면 아직 모름. */
export type MapBox = { w: number; h: number };
/** 이미지 크기 = 지도 칸 비율(긴 변 640, 짧은 변 최소 240). 칸 크기를 모르면 640×640. */
export function staticImageSize(box?: MapBox): { w: number; h: number } {
  if (!box || !(box.w > 0) || !(box.h > 0)) return { w: STATIC_SIZE, h: STATIC_SIZE };
  const short = Math.max(STATIC_MIN_SIDE, Math.round((STATIC_SIZE * Math.min(box.w, box.h)) / Math.max(box.w, box.h)));
  return box.w >= box.h ? { w: STATIC_SIZE, h: short } : { w: short, h: STATIC_SIZE };
}
const PAD = 48; // 핀·선이 이미지 가장자리에 붙지 않게 남기는 여백

/** 지도에서 강조할 대상: 이동 카드(구간, 도착 장소 id로 구분) 또는 장소 카드. */
export type MapFocus = { kind: "leg"; to: string } | { kind: "place"; id: string };
export const sameFocus = (a: MapFocus | null, b: MapFocus | null) =>
  !!a && !!b && a.kind === b.kind && (a.kind === "leg" ? a.to === (b as typeof a).to : a.id === (b as typeof a).id);

type Frame = { center: LatLng; zoom: number };
export type Box = { x0: number; y0: number; x1: number; y1: number };
/** day·color: [전체] 지도(여러 날)에서만 — 그 선·핀이 몇째 날이고 무슨 색인지(없으면 단일 루트 색). */
export type OverlayLine = { to: string; points: { x: number; y: number }[]; dashed: boolean; day?: number; color?: string };
export type OverlayPin = { id: string; label: string; x: number; y: number; start: boolean; day?: number; color?: string };
/** zoom = 바탕 이미지의 구글 줌(상세 지도 줌 16과 같은 확대를 계산하려고, staticOverlay가 늘 채움. 화면의 빈 자리 overlay엔 없음). */
/** width·height = 바탕 이미지 크기(좌표의 기준, 없으면 640×640). */
export type StaticOverlay = { lines: OverlayLine[]; pins: OverlayPin[]; zoom?: number; width?: number; height?: number };

// 웹 메르카토르(구글 지도 좌표계): 0~1 세계 좌표
const mx = (lng: number) => (lng + 180) / 360;
const my = (lat: number) => {
  const s = Math.sin((lat * Math.PI) / 180);
  return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
};
const unMy = (y: number) => (Math.atan(Math.exp((0.5 - y) * 2 * Math.PI)) * 360) / Math.PI - 90;
const round = (n: number) => +n.toFixed(6);

function allPoints(s: RouteState, start: LatLng | null): LatLng[] {
  return [...(start ? [start] : []), ...s.places, ...legPaths(s.legs, s.places, start).flatMap((l) => l.path)];
}

/** 모든 점이 여백 안에 들어가는 가장 큰 정수 줌과 그 가운데(이미지 좌표를 직접 계산하려고 구글 자동 맞춤 대신 씀). */
function frameOf(points: LatLng[], img: { w: number; h: number }): Frame {
  const xs = points.map((p) => mx(p.lng)), ys = points.map((p) => my(p.lat));
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  let zoom = 18;
  while (zoom > 0 && ((x1 - x0) * 256 * 2 ** zoom > img.w - 2 * PAD || (y1 - y0) * 256 * 2 ** zoom > img.h - 2 * PAD)) zoom--;
  return { center: { lat: round(unMy((y0 + y1) / 2)), lng: round(((x0 + x1) / 2) * 360 - 180) }, zoom };
}

function project(p: LatLng, f: Frame, img: { w: number; h: number }) {
  const w = 256 * 2 ** f.zoom;
  return { x: img.w / 2 + (mx(p.lng) - mx(f.center.lng)) * w, y: img.h / 2 + (my(p.lat) - my(f.center.lat)) * w };
}

/** P5 [전체] 지도: 모든 날의 출발점·장소·선 좌표. 한 날도 route가 없으면 그날은 장소만. */
function allDayPoints(s: RouteState): LatLng[] {
  return Array.from({ length: dayCount(s) }, (_, i) => {
    const v = dayView(s, i + 1);
    return allPoints(v, v.start ? { lat: v.start.lat, lng: v.start.lng } : null);
  }).flat();
}
const startOf = (s: RouteState): LatLng | null => (s.start ? { lat: s.start.lat, lng: s.start.lng } : null);

/**
 * 결과 화면 기본 지도(D-044 ①): 구글 Maps Static API 바탕 이미지 주소(핀·선 없음, POI 숨김, map_id 없음, 서명 없이 브라우저 키).
 * 핀과 선은 화면이 staticOverlay로 그 위에 그린다(카드를 누르면 선을 연하게 하려고).
 */
export function staticMapUrl(s: RouteState, start: LatLng | null, opts: { key: string; box?: MapBox }): string {
  const img = staticImageSize(opts.box);
  return staticUrl(frameOf(allPoints(s, start), img), img, opts.key);
}

/** 바탕 이미지(0~W·0~H 좌표) 위에 그릴 선(도보 폴리라인·전철 추정 점선)과 핀(출발, 방문 순서 1~n). start가 null이면 출발 핀 없음. */
export function staticOverlay(s: RouteState, start: LatLng | null, box?: MapBox, corrected?: (leg: Leg) => boolean): StaticOverlay {
  const img = staticImageSize(box);
  const f = frameOf(allPoints(s, start), img);
  return {
    zoom: f.zoom, width: img.w, height: img.h,
    // 보정한 구간은 점선 그대로 색만 파랑(결과.md 5-1-7)
    lines: legPaths(s.legs, s.places, start, corrected).map((l) => ({ to: l.to, dashed: l.dashed, ...(l.corrected ? { color: WALK_COLOR } : {}), points: l.path.map((p) => project(p, f, img)) })),
    pins: [
      ...(start ? [{ id: "start", label: START_LABEL, start: true, ...project(start, f, img) }] : []),
      ...s.places.map((p, i) => ({ id: p.id, label: String(i + 1), start: false, ...project(p, f, img) })),
    ],
  };
}

/** 루트 전체(핀·선)가 차지하는 이미지 좌표 상자: 처음 보기를 상세 지도 fitBounds(전체, 48)와 같게 맞출 때 씀. */
export function routeBox(o: StaticOverlay): Box | null {
  const pts = [...o.pins, ...o.lines.flatMap((l) => l.points)];
  if (!pts.length) return null;
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
}

/** 강조 대상이 차지하는 이미지 좌표 상자(구간 = 그 선 전체, 장소 = 핀 둘레). 없으면 null. */
export function focusBox(o: StaticOverlay, focus: MapFocus | null): Box | null {
  if (!focus) return null;
  const pts = focus.kind === "leg"
    ? o.lines.find((l) => l.to === focus.to)?.points ?? []
    : o.pins.filter((p) => p.id === focus.id).flatMap((p) => [{ x: p.x - 40, y: p.y - 40 }, { x: p.x + 40, y: p.y + 40 }]);
  if (!pts.length) return null;
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
}

/** 구글 Static Maps 주소(핀·선 없음, POI 숨김). */
function staticUrl(f: Frame, img: { w: number; h: number }, key: string): string {
  const q = new URLSearchParams({
    center: `${f.center.lat},${f.center.lng}`, zoom: String(f.zoom),
    size: `${img.w}x${img.h}`, scale: "2", language: "ko", region: "JP", style: "feature:poi|visibility:off",
  });
  q.append("key", key);
  return `https://maps.googleapis.com/maps/api/staticmap?${q}`;
}

/** P5 [전체] 탭 바탕 이미지: 모든 날의 출발점·장소·선을 감싸는 영역(여백 48px)으로 1장. 그 위에 staticOverlayAll이 날짜별 색으로 그린다. */
export function staticMapUrlAll(s: RouteState, opts: { key: string; box?: MapBox }): string {
  const img = staticImageSize(opts.box);
  return staticUrl(frameOf(allDayPoints(s), img), img, opts.key);
}

/** P5 [전체] 지도 덧그림: 모든 날의 선(도보 실선·추정 점선)과 핀(날마다 ①부터, 출발 핀은 날마다)을 날짜별 색으로. 핀 id = 장소 id(날짜 사이 중복 없음), 출발 핀 id = "start-{d}". */
export function staticOverlayAll(s: RouteState, box?: MapBox, corrected?: (leg: Leg, day: number) => boolean): StaticOverlay {
  const img = staticImageSize(box);
  const f = frameOf(allDayPoints(s), img);
  const lines: OverlayLine[] = [], pins: OverlayPin[] = [];
  for (let day = 1; day <= dayCount(s); day++) {
    const v = dayView(s, day), c = dayColor(day), start = startOf(v);
    legPaths(v.legs, v.places, start, corrected && ((l) => corrected(l, day))).forEach((l) =>
      lines.push({ to: l.to, dashed: l.dashed, day, color: c, points: l.path.map((p) => project(p, f, img)) }));
    if (start) pins.push({ id: `start-${day}`, label: START_LABEL, start: true, day, color: c, ...project(start, f, img) });
    v.places.forEach((p, i) => pins.push({ id: p.id, label: String(i + 1), start: false, day, color: c, ...project(p, f, img) }));
  }
  return { zoom: f.zoom, width: img.w, height: img.h, lines, pins };
}
