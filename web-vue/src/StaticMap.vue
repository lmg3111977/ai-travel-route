<script setup lang="ts">
// D-049: 정적 지도 이미지를 CSS transform으로 확대·축소·이동한다(구글 재요청 없음). 계산은 core map-zoom.
// 핀·선은 이미지 위 SVG로 그려(같은 transform), 카드를 누르면 다른 선을 연하게 하고 그 대상으로 확대한다.
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  INITIAL_VIEW, STATIC_SIZE, START_COLOR, TRANSIT_COLOR, WALK_COLOR, fitBox, focusBox, isInitialView, panBy, pinchStep,
  wheelFactor, zoomAt, type MapFocus, type Point, type StaticOverlay,
} from "@ai-travel/core";

const props = defineProps<{ src: string; alt: string; overlay: StaticOverlay; focus: MapFocus | null }>();
const emit = defineEmits<{ error: [] }>();

const frame = ref<HTMLElement>();
const view = ref({ ...INITIAL_VIEW });
const anim = ref(false); // 카드·초기화로 바뀔 때만 부드럽게, 손으로 움직일 때는 바로
const size = ref({ w: STATIC_SIZE, h: STATIC_SIZE });
function setView(v: typeof INITIAL_VIEW, animate = false) { anim.value = animate; view.value = v; }

watch(() => props.src, () => setView({ ...INITIAL_VIEW })); // 새 결과 이미지는 원래 크기로
watch(() => props.focus, (f) => {
  const box = focusBox(props.overlay, f);
  setView(box ? fitBox(box, size.value.w, size.value.h, STATIC_SIZE, 64) : { ...INITIAL_VIEW }, true);
});
const moved = computed(() => !isInitialView(view.value));
const layerStyle = computed(() => ({ transform: `translate(${view.value.x}px, ${view.value.y}px) scale(${view.value.scale})` }));
// SVG 한 단위가 화면에서 몇 px인지의 역수: 확대해도 핀·선 굵기는 화면 기준으로 같게
const u = computed(() => STATIC_SIZE / Math.min(size.value.w, size.value.h) / view.value.scale);
const lit = (to: string) => props.focus?.kind !== "leg" || props.focus.to === to;

let ro: ResizeObserver | undefined;
onMounted(() => {
  ro = new ResizeObserver(([e]) => { size.value = { w: e.contentRect.width, h: e.contentRect.height }; });
  ro.observe(frame.value!);
});
onBeforeUnmount(() => ro?.disconnect());

const pointers = new Map<number, Point>();
function local(e: { clientX: number; clientY: number }): Point {
  const r = frame.value!.getBoundingClientRect();
  return { x: e.clientX - r.left, y: e.clientY - r.top };
}
function onDown(e: PointerEvent) {
  if (e.button !== 0) return; // 마우스 왼쪽·터치·펜 접촉만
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
  const p = local(e);
  setView(zoomAt(view.value, wheelFactor(e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY), p.x, p.y)); // 1 = 줄 단위(Firefox)
}
function onDbl(e: MouseEvent) {
  const p = local(e);
  setView(zoomAt(view.value, 2, p.x, p.y));
}
function step(factor: number) { // +/− 버튼: 틀 가운데 기준
  const r = frame.value!.getBoundingClientRect();
  setView(zoomAt(view.value, factor, r.width / 2, r.height / 2), true);
}
</script>

<template>
  <div ref="frame" class="static-map" data-testid="static-map-frame" @pointerdown="onDown" @pointermove="onMove"
       @pointerup="onUp" @pointercancel="onUp" @wheel.prevent="onWheel" @dblclick="onDbl">
    <div class="static-layer" :class="{ anim }" :style="layerStyle">
      <img data-testid="static-map" :src="src" :alt="alt" draggable="false" @error="emit('error')">
      <svg :viewBox="`0 0 ${STATIC_SIZE} ${STATIC_SIZE}`" aria-hidden="true">
        <polyline v-for="l in overlay.lines" :key="l.to" data-testid="static-line" :data-to="l.to"
                  :points="l.points.map((p) => `${p.x},${p.y}`).join(' ')" fill="none"
                  :stroke="l.dashed ? TRANSIT_COLOR : WALK_COLOR" :stroke-width="(focus?.kind === 'leg' && lit(l.to) ? 6 : 4) * u"
                  :stroke-dasharray="l.dashed ? `${6 * u} ${6 * u}` : undefined" stroke-linecap="round" stroke-linejoin="round"
                  :opacity="lit(l.to) ? 0.9 : 0.2" />
        <g v-for="p in overlay.pins" :key="p.id">
          <circle :cx="p.x" :cy="p.y" :r="11 * u" :fill="p.start ? START_COLOR : WALK_COLOR" stroke="#fff" :stroke-width="2 * u" />
          <text :x="p.x" :y="p.y" :font-size="12 * u" fill="#fff" font-weight="600" text-anchor="middle"
                dominant-baseline="central">{{ p.label }}</text>
        </g>
      </svg>
    </div>
  </div>
  <div class="zoom-ctl">
    <button type="button" aria-label="확대" data-testid="zoom-in" @click="step(1.5)">+</button>
    <button type="button" aria-label="축소" data-testid="zoom-out" @click="step(1 / 1.5)">−</button>
  </div>
  <button v-if="moved" type="button" class="zoom-reset" data-testid="zoom-reset" @click="setView({ ...INITIAL_VIEW }, true)">위치 초기화</button>
</template>
