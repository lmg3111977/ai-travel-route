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
 * 틀(w×h) 안에 object-fit: contain으로 놓인 정사각 이미지(한 변 imgSize)에서, 이미지 좌표 상자가
 * 틀 가운데에 여백 pad를 두고 보이도록 하는 보기(배율은 1~4배로 묶음).
 */
export function fitBox(b: { x0: number; y0: number; x1: number; y1: number }, w: number, h: number, imgSize: number, pad = 40): ZoomView {
  const side = Math.min(w, h), k = side / imgSize;
  const bw = Math.max((b.x1 - b.x0) * k, 1), bh = Math.max((b.y1 - b.y0) * k, 1);
  const scale = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.min((w - 2 * pad) / bw, (h - 2 * pad) / bh)));
  const cx = (w - side) / 2 + k * (b.x0 + b.x1) / 2, cy = (h - side) / 2 + k * (b.y0 + b.y1) / 2;
  return { scale, x: w / 2 - scale * cx, y: h / 2 - scale * cy };
}

/**
 * 상세 지도의 장소 카드 동작(`panTo` + `setZoom(max(현재, 16))`)과 같은 보기: 이미지 좌표 pt를 틀 가운데에 두고,
 * 구글 줌 minZoom(기본 16)에 해당하는 배율 이상으로(지금 더 크면 그대로, 1~4배로 묶음).
 * 이미지는 구글 줌 imgZoom으로 받은 imgSize 한 변이 틀 짧은 변(side)에 맞춰 보이므로 배율 s = 구글 줌 imgZoom + log2(s × side / imgSize).
 */
export function zoomToward(pt: Point, cur: ZoomView, w: number, h: number, imgSize: number, imgZoom: number, minZoom = 16): ZoomView {
  const side = Math.min(w, h), k = side / imgSize;
  const scale = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, cur.scale, 2 ** (minZoom - imgZoom) / k));
  const cx = (w - side) / 2 + k * pt.x, cy = (h - side) / 2 + k * pt.y;
  return { scale, x: w / 2 - scale * cx, y: h / 2 - scale * cy };
}

/** 배율 scale이 상세 지도(구글 지도)의 몇 줌에 해당하는지. */
export const googleZoomOf = (scale: number, w: number, h: number, imgSize: number, imgZoom: number) =>
  imgZoom + Math.log2((scale * Math.min(w, h)) / imgSize);
