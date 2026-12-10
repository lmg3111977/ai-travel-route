<script setup lang="ts">
// D-049: 정적 지도 이미지를 CSS transform으로 확대·축소·이동한다(구글 재요청 없음). 계산은 core map-zoom.
// 핀·선은 이미지 위 SVG로 그려(같은 transform), 카드를 누르면 다른 선을 연하게 하고 그 대상으로 확대한다.
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  INITIAL_VIEW, MAX_ZOOM, MIN_ZOOM, STATIC_SIZE, START_COLOR, TRANSIT_COLOR, WALK_COLOR, clampView, color, coverOf, fitBox, focusBox, motion, panBy, routeBox,
  pinchStep, wheelFactor, zoomAt, zoomToward, type MapFocus, type Point, type StaticOverlay, type ZoomView,
} from "@ai-travel/core";

// names: 장소 id → 이름(번호 핀 버튼 이름 "{n}번 {이름}"용)
// startTitle: 출발 핀 말풍선("{이름} 출발", 핀은 aria-hidden이라 눈으로 보는 보조)
// active: 지금 보이는 지도인지(여러 날은 날짜 탭마다 지도 한 장씩 두고 숨겨 둠). 다시 보이게 되면 그 지도의 전체 보기로 돌아간다
// padRight: 보정 패널이 지도 오른쪽을 가린 폭(px). 고른 구간 선이 그만큼 뺀 왼쪽 영역에 맞춰진다(결과.md 5-1-5)
const props = withDefaults(defineProps<{ src: string; alt: string; overlay: StaticOverlay; focus: MapFocus | null; names?: Record<string, string>; startTitle?: string; active?: boolean; padRight?: number }>(),
  { names: () => ({}), active: true, padRight: 0 });
// pick: 장소 번호 핀을 눌렀다(마우스·터치·Enter·Space) — 화면이 카드를 누른 것과 같게 처리. [전체] 지도(여러 날) 핀은 일차(day)도 넘긴다
const emit = defineEmits<{ error: []; pick: [id: string, day?: number] }>();
// 번호 핀에서 시작한 누름은 지도 끌기·더블클릭 확대가 아니라 핀 누르기
const onPin = (e: Event) => !!(e.target as Element).closest?.("[data-pin]");

const frame = ref<HTMLElement>();
const view = ref({ ...INITIAL_VIEW });
const layer = ref<HTMLElement>();
// 바탕 이미지 크기(칸 비율로 받은 W×H, overlay가 알려 줌). 칸 크기는 늘 바뀔 수 있고 이미지는 cover로 칸을 덮는다
const imgW = computed(() => props.overlay.width ?? STATIC_SIZE);
const imgH = computed(() => props.overlay.height ?? STATIC_SIZE);
const size = ref({ w: imgW.value, h: imgH.value });
const cover = computed(() => coverOf(size.value.w, size.value.h, imgW.value, imgH.value));
const imgBox = computed(() => { // 이미지가 놓일 자리(틀 px, 넘치는 쪽은 음수 오프셋)
  const { k, ox, oy } = cover.value;
  return { left: `${ox}px`, top: `${oy}px`, width: `${imgW.value * k}px`, height: `${imgH.value * k}px` };
});
// M4: 카드·번호·초기화·[+][−]로 바뀔 때만 움직임(motion 토큰), 손으로 끌기·휠·핀치·더블클릭은 바로.
// 상세 지도처럼 "지금 보이는 위치 → 새 목표"로 곧장, 처음부터 끝까지 같은 속도(linear)로 움직인다(민규 2026-12-10).
let run: Animation | undefined;
/** 화면에 지금 보이는 보기(움직이는 중이면 그 중간 값). */
function shown(): ZoomView {
  const m = run && layer.value && /^matrix\(([^)]+)\)/.exec(getComputedStyle(layer.value).transform);
  if (!m) return view.value;
  const [a, , , , e, f] = m[1].split(",").map(Number);
  return { scale: a, x: e, y: f };
}
const css = (v: ZoomView) => `translate(${v.x}px, ${v.y}px) scale(${v.scale})`;
function setView(target: ZoomView, animate = false) {
  const from = shown(); // 이동 중에 다시 누르면 지금 위치에서 이어 간다
  run?.cancel(); run = undefined;
  const v = clampView(target, size.value.w, size.value.h, imgW.value, imgH.value, Math.max(1, size.value.w - props.padRight)); // 어떤 보기도 이미지 밖이 안 보이게(패널이 가린 오른쪽은 빼고)
  view.value = v;
  const el = layer.value;
  if (!animate || !el?.animate || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  const a = el.animate([{ transform: css(from) }, { transform: css(v) }],
    { duration: parseFloat(motion.focus), easing: motion.easing });
  a.finished?.catch(() => {}); // 취소(cancel)는 정상 흐름. happy-dom은 이 거부를 처리 안 된 오류로 내므로 받아 둔다
  a.onfinish = () => { if (run === a) run = undefined; };
  run = a;
}
/** 손으로 움직이기 시작: 움직임을 멈추고 지금 보이는 곳에서 이어 간다. */
function settle() { if (run) setView(shown()); }

// 처음 보기 = 상세 지도 fitBounds(전체, 48)처럼 루트 전체가 틀에 여백 48px로 꽉 차는 보기(1배 아래로는 줄이지 않음)
const home = computed(() => {
  const b = routeBox(props.overlay);
  return b ? fitBox(b, size.value.w, size.value.h, imgW.value, imgH.value, 48) : { ...INITIAL_VIEW };
});
const same = (a: ZoomView, b: ZoomView) => Math.abs(a.scale - b.scale) < 1e-6 && Math.abs(a.x - b.x) < 0.5 && Math.abs(a.y - b.y) < 0.5;
watch(() => props.src, () => setView(home.value)); // 새 결과 이미지는 전체 보기로
watch(home, (n, o) => { if (same(view.value, o)) setView(n); }); // 틀 크기가 바뀌면 전체 보기도 따라감
watch(() => props.active, (on) => { if (on) setView(home.value); }); // 날짜 탭으로 돌아오면 그 지도의 전체 보기(번호는 날마다 ①부터)
onMounted(() => {
  const el = frame.value!; // 처음부터 실제 칸 크기로(0이면 jsdom 등: 이미지 크기 그대로)
  if (el.clientWidth > 0 && el.clientHeight > 0) size.value = { w: el.clientWidth, h: el.clientHeight };
  setView(home.value);
});
watch(size, () => { if (!run) setView(view.value); }); // 칸 크기가 바뀌면 지금 보기도 이미지 밖이 안 보이게 다시 묶는다
// 상세 지도와 같게: 장소 = 그 핀을 가운데로 + 구글 줌 max(현재, 16), 구간 = 그 선을 여백 80px로 맞춤, 해제 = 전체 보기
function refocus(f: MapFocus | null) {
  const { w, h } = size.value;
  const pin = f?.kind === "place" ? props.overlay.pins.find((p) => p.id === f.id) : undefined;
  const box = f?.kind === "leg" ? focusBox(props.overlay, f) : null;
  setView(pin ? zoomToward(pin, view.value, w, h, imgW.value, imgH.value, props.overlay.zoom ?? 0)
    : box ? fitBox(box, w, h, imgW.value, imgH.value, 80, props.padRight) : home.value, true);
}
watch(() => props.focus, refocus);
watch(() => props.padRight, () => { if (props.focus?.kind === "leg") refocus(props.focus); else setView(view.value); }); // 패널을 열고 닫으면 고른 구간을 다시 맞춘다
const moved = computed(() => !same(view.value, home.value));
// 확대 끝에 닿으면 그 버튼은 더 할 일이 없으니 비활성(감사 A24). zoomAt이 1~4배로 묶는다
const atMax = computed(() => view.value.scale >= MAX_ZOOM);
const atMin = computed(() => view.value.scale <= MIN_ZOOM);
const layerStyle = computed(() => ({ transform: css(view.value) }));
// SVG 한 단위가 화면에서 몇 px인지의 역수: 확대해도 핀·선 굵기는 화면 기준으로 같게
const u = computed(() => 1 / (cover.value.k * view.value.scale));
const lit = (to: string) => props.focus?.kind !== "leg" || props.focus.to === to;
// [전체] 지도(여러 날)의 핀·선은 날짜별 색, 핀 이름은 "{d}일차 {n}번 {이름}"(번호가 날마다 ①부터)
const pinName = (p: { id: string; label: string; day?: number }) => `${p.day != null ? `${p.day}일차 ` : ""}${p.label}번 ${props.names[p.id] ?? ""}`.trim();
// 출발 표시는 맨 나중에 그려 가까운 1번 핀에 가리지 않게, 고른 번호는 그 앞(다른 번호에 가리지 않게)
const rank = (p: { id: string; start: boolean }) => (p.start ? 2 : picked(p.id) ? 1 : 0);
const pins = computed(() => [...props.overlay.pins].sort((a, b) => rank(a) - rank(b)));
const picked = (id: string) => props.focus?.kind === "place" && props.focus.id === id;

let ro: ResizeObserver | undefined;
onMounted(() => {
  // 상세 지도로 바꿔 v-show로 숨으면 0×0이 온다: 그대로 쓰면 u가 무한대라 SVG 속성 오류 → 마지막 정상 크기 유지
  ro = new ResizeObserver(([e]) => {
    const { width: w, height: h } = e.contentRect;
    if (w > 0 && h > 0) size.value = { w, h };
  });
  ro.observe(frame.value!);
});
onBeforeUnmount(() => ro?.disconnect());

const pointers = new Map<number, Point>();
function local(e: { clientX: number; clientY: number }): Point {
  const r = frame.value!.getBoundingClientRect();
  return { x: e.clientX - r.left, y: e.clientY - r.top };
}
function onDown(e: PointerEvent) {
  if (e.button !== 0 || onPin(e)) return; // 마우스 왼쪽·터치·펜 접촉만, 핀 위는 끌지 않음(포인터를 잡으면 click이 핀에 안 감)
  settle();
  frame.value!.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, local(e));
}
function onMove(e: PointerEvent) {
  const prev = pointers.get(e.pointerId);
  if (!prev) return;
  const next = local(e);
  if (pointers.size === 1) setView(panBy(view.value, next.x - prev.x, next.y - prev.y));
  else if (pointers.size === 2) {
    const other = [...pointers].find(([id]) => id !== e.pointerId)![1];
    setView(pinchStep(view.value, [prev, other], [next, other]));
  }
  pointers.set(e.pointerId, next);
}
function onUp(e: PointerEvent) { pointers.delete(e.pointerId); }
function onWheel(e: WheelEvent) {
  settle();
  const p = local(e);
  setView(zoomAt(view.value, wheelFactor(e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY), p.x, p.y)); // 1 = 줄 단위(Firefox)
}
function onDbl(e: MouseEvent) {
  if (onPin(e)) return;
  settle();
  const p = local(e);
  setView(zoomAt(view.value, 2, p.x, p.y));
}
// 확대 중에 Tab으로 틀 밖 번호에 초점이 가면 브라우저가 틀(overflow: hidden)을 스크롤해 그림이 어긋난다 →
// 스크롤은 늘 0으로 되돌리고, 그 번호가 틀 밖이면 전체 보기로 돌아가 초점 고리가 보이게 한다
function unscroll() { frame.value!.scrollTop = 0; frame.value!.scrollLeft = 0; }
function onPinFocus(e: FocusEvent) {
  unscroll();
  const pin = e.currentTarget as Element;
  if (!pin.matches(":focus-visible")) return; // 마우스로 누른 초점은 보던 확대·위치를 그대로 둔다
  const f = frame.value!.getBoundingClientRect(), p = pin.getBoundingClientRect();
  if (p.left < f.left || p.right > f.right || p.top < f.top || p.bottom > f.bottom) setView(home.value, true);
}
function step(factor: number) { // +/− 버튼: 틀 가운데 기준
  const r = frame.value!.getBoundingClientRect();
  setView(zoomAt(view.value, factor, r.width / 2, r.height / 2), true);
}
</script>

<template>
  <div ref="frame" class="static-map" data-testid="static-map-frame" @pointerdown="onDown" @pointermove="onMove"
       @pointerup="onUp" @pointercancel="onUp" @wheel.prevent="onWheel" @dblclick="onDbl" @scroll="unscroll">
    <div ref="layer" class="static-layer" :style="layerStyle">
      <img data-testid="static-map" :src="src" :alt="alt" :style="imgBox" draggable="false" @error="emit('error')">
      <svg :viewBox="`0 0 ${imgW} ${imgH}`" :style="imgBox">
        <g aria-hidden="true">
          <polyline v-for="l in overlay.lines" :key="`${l.day ?? 0}-${l.to}`" data-testid="static-line" :data-to="l.to" :data-day="l.day"
                    :points="l.points.map((p) => `${p.x},${p.y}`).join(' ')" fill="none"
                    :stroke="l.color ?? (l.dashed ? TRANSIT_COLOR : WALK_COLOR)" :stroke-width="(focus?.kind === 'leg' && lit(l.to) ? 7 : 5) * u"
                    :stroke-dasharray="l.dashed ? `${9 * u} ${6 * u}` : undefined" stroke-linecap="round" stroke-linejoin="round"
                    :opacity="lit(l.to) ? 0.85 : 0.2" />
        </g>
        <!-- 노선도형(V6): 정거장 = 흰 원 + 파란 테두리·파란 번호(고른 장소는 채움), 출발 = 검은 사각 "출발".
             장소 번호는 버튼: 누르거나 Enter·Space면 그 카드를 고른 것과 같다(44px 투명 누름 영역, 초점은 검은 고리) -->
        <template v-for="p in pins" :key="`${p.day ?? 0}-${p.id}`">
          <g v-if="p.start" data-testid="static-pin" aria-hidden="true">
            <title v-if="startTitle">{{ startTitle }}</title>
            <rect :x="p.x - 17 * u" :y="p.y - 12 * u" :width="34 * u" :height="24 * u" :rx="5 * u" :fill="START_COLOR" />
            <text :x="p.x" :y="p.y" :font-size="11 * u" :fill="color.onDark"
                  font-weight="800" text-anchor="middle" dominant-baseline="central">{{ p.label }}</text>
          </g>
          <g v-else data-testid="static-pin" data-pin class="pin-btn" role="button" tabindex="0" :data-day="p.day"
             :aria-label="pinName(p)" :aria-pressed="picked(p.id)"
             @focus="onPinFocus" @click="emit('pick', p.id, p.day)" @keydown.enter.prevent="emit('pick', p.id, p.day)" @keydown.space.prevent="emit('pick', p.id, p.day)">
            <circle class="pin-hit" :cx="p.x" :cy="p.y" :r="22 * u" fill="transparent" />
            <circle class="pin-ring" :cx="p.x" :cy="p.y" :r="17 * u" fill="none" :stroke="color.ink" :stroke-width="3 * u" />
            <circle :cx="p.x" :cy="p.y" :r="(picked(p.id) ? 13.5 : 12.5) * u" :fill="color.bg" :stroke="picked(p.id) ? color.pick : (p.color ?? WALK_COLOR)" :stroke-width="3 * u" />
            <text :x="p.x" :y="p.y" :font-size="13 * u" :fill="p.color ?? WALK_COLOR"
                  font-weight="800" text-anchor="middle" dominant-baseline="central">{{ p.label }}</text>
          </g>
        </template>
      </svg>
    </div>
  </div>
  <div class="zoom-ctl">
    <button type="button" aria-label="확대" data-testid="zoom-in" :disabled="atMax" @click="step(1.5)">+</button>
    <button type="button" aria-label="축소" data-testid="zoom-out" :disabled="atMin" @click="step(1 / 1.5)">−</button>
  </div>
  <button v-if="moved" type="button" class="map-btn zoom-reset" data-testid="zoom-reset" @click="setView(home, true)">위치 초기화</button>
</template>
