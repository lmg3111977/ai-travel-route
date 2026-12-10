/**
 * 결과 화면 정적 지도 이미지의 확대·이동 계산(D-049). 같은 이미지를 CSS transform으로만 키운다(구글 재요청 없음).
 * 화면 좌표 = (x, y) + scale × 이미지 좌표. CSS는 `transform-origin: 0 0; transform: translate(x, y) scale(scale)`.
 */
export type ZoomView = { scale: number; x: number; y: number };
export type Point = { x: number; y: number };

export const MIN_ZOOM = 1;
export const MAX_ZOOM = 4;
export const INITIAL_VIEW: ZoomView = Object.freeze({ scale: 1, x: 0, y: 0 });

export const isInitialView = (v: ZoomView) => v.scale === 1 && v.x === 0 && v.y === 0;

/** (px, py) 화면 지점 아래의 이미지 지점이 그 자리에 남도록 배율을 factor배(1~4배로 묶음) 한다. */
export function zoomAt(v: ZoomView, factor: number, px: number, py: number): ZoomView {
  const scale = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, v.scale * factor));
  const k = scale / v.scale;
  return { scale, x: px - (px - v.x) * k, y: py - (py - v.y) * k };
}

export const panBy = (v: ZoomView, dx: number, dy: number): ZoomView => ({ scale: v.scale, x: v.x + dx, y: v.y + dy });

/** 휠 한 번의 배율(deltaY 양수 = 아래로 = 축소). */
export const wheelFactor = (deltaY: number) => Math.exp(-deltaY * 0.002);

/** 두 손가락이 prev → next로 움직였을 때: 거리 비율로 옛 중심 기준 확대한 뒤, 중심이 움직인 만큼 옮긴다. */
export function pinchStep(v: ZoomView, prev: [Point, Point], next: [Point, Point]): ZoomView {
  const mid = (p: [Point, Point]) => ({ x: (p[0].x + p[1].x) / 2, y: (p[0].y + p[1].y) / 2 });
  const dist = (p: [Point, Point]) => Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y);
  const a = mid(prev), b = mid(next);
  const d = dist(prev);
  const zoomed = zoomAt(v, d ? dist(next) / d : 1, a.x, a.y);
  return panBy(zoomed, b.x - a.x, b.y - a.y);
}

/**
 * 틀(w×h)을 빈 곳 없이 덮도록(cover) 놓인 이미지(imgW×imgH)의 기준: 배율 k(이미지 1px = 틀 k px)와 틀 안 왼쪽 위 오프셋(넘치는 쪽은 음수).
 * 화면 좌표(배율 1일 때) = 오프셋 + k × 이미지 좌표. 최소 확대(MIN_ZOOM = 1)가 곧 cover 배율이다.
 */
export function coverOf(w: number, h: number, imgW: number, imgH: number) {
  const k = Math.max(w / imgW, h / imgH);
  return { k, ox: (w - imgW * k) / 2, oy: (h - imgH * k) / 2 };
}

/** 어떤 보기도 이미지 밖(빈 곳)이 틀 안에 보이지 않게 위치를 묶는다(배율은 그대로). visW는 오른쪽이 패널에 가려졌을 때 실제로 보이는 폭(기본 w). */
export function clampView(v: ZoomView, w: number, h: number, imgW: number, imgH: number, visW = w): ZoomView {
  const { ox, oy } = coverOf(w, h, imgW, imgH);
  const lim = (t: number, size: number, o: number, vis = size) => Math.min(-v.scale * o, Math.max(vis - v.scale * (size - o), t));
  return { scale: v.scale, x: lim(v.x, w, ox, visW), y: lim(v.y, h, oy) };
}

/**
 * 이미지 좌표 상자가 틀 가운데에 여백 pad를 두고 보이도록 하는 보기(배율은 1~4배, 위치는 이미지 밖이 안 보이게).
 * padRight > 0이면 틀 오른쪽 padRight px를 패널이 가린 것으로 보고, 가려지지 않은 왼쪽 영역(w − padRight)의 가운데에 맞춘다.
 * 이미지는 실제 틀(w) 기준 cover로 놓여 있으므로 오프셋·cover 배율은 w로 계산하고, 배율과 목표 중심만 좁힌 영역으로 정한다.
 */
export function fitBox(b: { x0: number; y0: number; x1: number; y1: number }, w: number, h: number, imgW: number, imgH: number, pad = 40, padRight = 0): ZoomView {
  const { k, ox, oy } = coverOf(w, h, imgW, imgH);
  const bw = Math.max((b.x1 - b.x0) * k, 1), bh = Math.max((b.y1 - b.y0) * k, 1);
  const tw = Math.max(1, w - Math.max(0, padRight)); // 가려지지 않은 영역의 너비
  const scale = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.min((tw - 2 * pad) / bw, (h - 2 * pad) / bh)));
  const cx = ox + k * (b.x0 + b.x1) / 2, cy = oy + k * (b.y0 + b.y1) / 2;
  return clampView({ scale, x: tw / 2 - scale * cx, y: h / 2 - scale * cy }, w, h, imgW, imgH, tw);
}

/**
 * 상세 지도의 장소 카드 동작(`panTo` + `setZoom(max(현재, 16))`)과 같은 보기: 이미지 좌표 pt를 틀 가운데에 두고(가장자리 근처면 이미지 밖이 안 보이는 데까지),
 * 구글 줌 minZoom(기본 16)에 해당하는 배율 이상으로(지금 더 크면 그대로, 1~4배로 묶음).
 * 이미지는 구글 줌 imgZoom으로 받았고 배율 1에서 이미지 1px = k 틀 px이므로 배율 s = 구글 줌 imgZoom + log2(s × k).
 */
export function zoomToward(pt: Point, cur: ZoomView, w: number, h: number, imgW: number, imgH: number, imgZoom: number, minZoom = 16): ZoomView {
  const { k, ox, oy } = coverOf(w, h, imgW, imgH);
  const scale = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, cur.scale, 2 ** (minZoom - imgZoom) / k));
  const cx = ox + k * pt.x, cy = oy + k * pt.y;
  return clampView({ scale, x: w / 2 - scale * cx, y: h / 2 - scale * cy }, w, h, imgW, imgH);
}

/** 배율 scale이 상세 지도(구글 지도)의 몇 줌에 해당하는지. */
export const googleZoomOf = (scale: number, w: number, h: number, imgW: number, imgH: number, imgZoom: number) =>
  imgZoom + Math.log2(scale * coverOf(w, h, imgW, imgH).k);

/** 상세 지도(구글)의 시점: 가운데와 줌. */
export type Camera = { lat: number; lng: number; zoom: number };
export const mercX = (lng: number) => (lng + 180) / 360;
export const mercY = (lat: number) => { const r = (lat * Math.PI) / 180; return (1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2; };
export const mercLat = (y: number) => (Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180) / Math.PI;

/**
 * 점들을 w×h 틀에 사방 여백 padding으로 맞추는 시점(구글 `fitBounds(b, padding)`와 같은 뜻). 확대는 지도의 maxZoom까지(기본 22):
 * 이전 `fitBounds`처럼 짧은 구간도 한도 안에서 끝까지 확대한다.
 * 구글 지도 JS에는 줌 애니메이션이 없어 카드 이동을 직접 움직이려면 도착 시점을 미리 알아야 한다. 틀 크기를 모르면 null.
 */
export function fitCamera(pts: { lat: number; lng: number }[], w: number, h: number, padding: number, maxZoom = 22, padRight = 0): Camera | null {
  if (!pts.length || !(w > 0) || !(h > 0)) return null;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const p of pts) {
    const x = mercX(p.lng), y = mercY(p.lat);
    if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  const pr = Math.max(0, Math.min(padRight, w - 1)); // 오른쪽을 패널이 가린 폭: 가려지지 않은 왼쪽 영역에 맞춘다
  const availW = Math.max(1, w - pr - 2 * padding), availH = Math.max(1, h - 2 * padding);
  const zoom = Math.min(maxZoom, Math.log2(Math.min(availW / (Math.max(x1 - x0, 1e-12) * 256), availH / (Math.max(y1 - y0, 1e-12) * 256))));
  const cx = (x0 + x1) / 2 + pr / 2 / (256 * 2 ** zoom); // 구글 지도는 가운데가 틀 가운데라, 가려진 폭의 절반만큼 오른쪽으로
  return { lat: mercLat((y0 + y1) / 2), lng: cx * 360 - 180, zoom };
}

/**
 * 시점 a→b의 k(0~1) 지점. 정적 지도의 CSS translate+scale 선형 보간과 같다: 배율 S=2^zoom을 선형으로 섞고,
 * 가운데(메르카토르)는 S로 가중해 섞는다. 그래서 확대하며 가도 목표 점의 화면 거리가 줄기만 하고 화면 밖으로 밀리지 않는다.
 */
export function lerpCamera(a: Camera, b: Camera, k: number): Camera {
  if (k <= 0) return { ...a };
  if (k >= 1) return { ...b }; // 끝은 부동소수 오차 없이 목표 그대로
  const sa = 2 ** a.zoom, sb = 2 ** b.zoom, s = (1 - k) * sa + k * sb;
  const mix = (ca: number, cb: number) => ((1 - k) * sa * ca + k * sb * cb) / s;
  return { lat: mercLat(mix(mercY(a.lat), mercY(b.lat))), lng: mix(mercX(a.lng), mercX(b.lng)) * 360 - 180, zoom: Math.log2(s) };
}

/** `motion.easing` 값 → 진행도 변환. 지원하지 않는 값(cubic-bezier 등)은 linear로 둔다. */
export function easeOf(name: string): (k: number) => number {
  switch (name.trim()) {
    case "ease-in": return (k) => k * k;
    case "ease-out": return (k) => 1 - (1 - k) * (1 - k);
    case "ease-in-out": return (k) => (k < 0.5 ? 2 * k * k : 1 - 2 * (1 - k) * (1 - k));
    default: return (k) => k;
  }
}
