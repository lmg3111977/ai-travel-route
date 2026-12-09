<script setup lang="ts">
// L7 별점(0.5~5, 반 개 단위). 별의 왼쪽 반을 누르면 반 개, 오른쪽 반이면 한 개까지.
// 키보드·화면 읽기는 별 줄 전체가 slider 하나(화살표 = 반 개, Home·End = 0.5·5)
import { starFill, starsLabel, starsPicked, stepStars } from "@ai-travel/core";

const props = defineProps<{ modelValue: number; label: string; disabled?: boolean }>();
const emit = defineEmits<{ "update:modelValue": [v: number] }>();
const STAR = "M12 2.6l2.9 6 6.6.8-4.9 4.5 1.3 6.5L12 17.2l-5.9 3.2 1.3-6.5-4.9-4.5 6.6-.8z";

function set(v: number) {
  if (!props.disabled) emit("update:modelValue", v);
}
const KEYS: Record<string, (v: number) => number> = {
  ArrowRight: (v) => stepStars(v, 1), ArrowUp: (v) => stepStars(v, 1),
  ArrowLeft: (v) => stepStars(v, -1), ArrowDown: (v) => stepStars(v, -1),
  Home: () => 0.5, End: () => 5,
};
function key(e: KeyboardEvent) {
  const f = KEYS[e.key];
  if (!f) return;
  e.preventDefault();
  set(f(props.modelValue));
}
</script>

<template>
  <div class="stars" role="slider" tabindex="0" data-testid="stars" :aria-label="label"
       aria-valuemin="0.5" aria-valuemax="5" :aria-valuenow="modelValue || undefined"
       :aria-valuetext="starsLabel(modelValue)" :aria-disabled="disabled || undefined" @keydown="key">
    <span v-for="i in 5" :key="i" class="star" :class="starFill(modelValue, i - 1)">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path class="o" :d="STAR" /></svg>
      <span class="fill" aria-hidden="true"><svg viewBox="0 0 24 24"><path :d="STAR" /></svg></span>
      <span class="hit l" :data-testid="`star-${i - 1}-l`" aria-hidden="true" @click="set(starsPicked(i - 1, true))" />
      <span class="hit r" :data-testid="`star-${i - 1}-r`" aria-hidden="true" @click="set(starsPicked(i - 1, false))" />
    </span>
  </div>
</template>

<style scoped>
/* 별 하나 48px(반 개 누르는 칸 24px 이상, WCAG 2.5.8). 색은 강조색 하나(파랑)만: 채운 별 = 파랑, 빈 별 = 테두리 */
.stars { display: inline-flex; border-radius: var(--radius-md); }
.stars[aria-disabled="true"] { opacity: 0.6; }
.star { position: relative; width: 48px; height: var(--size-touch); display: inline-flex; align-items: center; justify-content: center; cursor: pointer; }
.stars[aria-disabled="true"] .star { cursor: default; }
.star svg { width: 32px; height: 32px; display: block; }
.o { fill: none; stroke: var(--color-line-input); stroke-width: 1.5; stroke-linejoin: round; }
.fill { position: absolute; left: 8px; top: 50%; width: 0; height: 32px; overflow: hidden; transform: translateY(-50%); }
.fill svg { fill: var(--color-route); stroke: var(--color-route); stroke-width: 1.5; stroke-linejoin: round; }
.half .fill { width: 16px; }
.full .fill { width: 32px; }
.hit { position: absolute; top: 0; bottom: 0; width: 50%; }
.hit.l { left: 0; }
.hit.r { right: 0; }
</style>
