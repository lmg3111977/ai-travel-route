<script setup lang="ts">
// D-049: 정적 지도 이미지를 CSS transform으로 확대·축소·이동한다(구글 재요청 없음). 계산은 core map-zoom.
import { computed, ref, watch } from "vue";
import { INITIAL_VIEW, isInitialView, panBy, pinchStep, wheelFactor, zoomAt, type Point } from "@ai-travel/core";

const props = defineProps<{ src: string; alt: string }>();
const emit = defineEmits<{ error: [] }>();

const frame = ref<HTMLElement>();
const view = ref({ ...INITIAL_VIEW });
watch(() => props.src, () => { view.value = { ...INITIAL_VIEW }; }); // 새 결과 이미지는 원래 크기로
const moved = computed(() => !isInitialView(view.value));
const imgStyle = computed(() => ({ transform: `translate(${view.value.x}px, ${view.value.y}px) scale(${view.value.scale})` }));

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
  if (pointers.size === 1) view.value = panBy(view.value, next.x - prev.x, next.y - prev.y);
  else if (pointers.size === 2) {
    const other = [...pointers].find(([id]) => id !== e.pointerId)![1];
    view.value = pinchStep(view.value, [prev, other], [next, other]);
  }
  pointers.set(e.pointerId, next);
}
function onUp(e: PointerEvent) { pointers.delete(e.pointerId); }
function onWheel(e: WheelEvent) {
  const p = local(e);
  view.value = zoomAt(view.value, wheelFactor(e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY), p.x, p.y); // 1 = 줄 단위(Firefox)
}
function onDbl(e: MouseEvent) {
  const p = local(e);
  view.value = zoomAt(view.value, 2, p.x, p.y);
}
function step(factor: number) { // +/− 버튼: 틀 가운데 기준
  const r = frame.value!.getBoundingClientRect();
  view.value = zoomAt(view.value, factor, r.width / 2, r.height / 2);
}
</script>

<template>
  <div ref="frame" class="static-map" data-testid="static-map-frame" @pointerdown="onDown" @pointermove="onMove"
       @pointerup="onUp" @pointercancel="onUp" @wheel.prevent="onWheel" @dblclick="onDbl">
    <img data-testid="static-map" :src="src" :alt="alt" :style="imgStyle" draggable="false" @error="emit('error')">
  </div>
  <div class="zoom-ctl">
    <button type="button" aria-label="확대" data-testid="zoom-in" @click="step(1.5)">+</button>
    <button type="button" aria-label="축소" data-testid="zoom-out" @click="step(1 / 1.5)">−</button>
  </div>
  <button v-if="moved" type="button" class="zoom-reset" data-testid="zoom-reset" @click="view = { ...INITIAL_VIEW }">위치 초기화</button>
</template>
