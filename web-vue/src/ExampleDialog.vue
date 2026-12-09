<script setup lang="ts">
import { ref } from "vue";

// 예시 루트 창(D-054: 누를 때만 보임). 결과 타임라인과 같은 칸(D-059 ②: 왼쪽 = 도착 시각 + 머무는 시간).
// 장소·시각은 예시 값이다(시안 v5와 같음). [이 조건으로 채우기] = 반나절·난바·관광지+맛집(날짜는 그대로).
const emit = defineEmits<{ fill: [] }>();
const dlg = ref<HTMLDialogElement>();
let opener: HTMLElement | null = null;

const STOPS = [
  { at: "10:12", stay: 20, name: "난바 야사카 신사", theme: "sight", walk: 12 },
  { at: "10:42", stay: 45, name: "센니치마에 도구야스지 상점가", theme: "sight", walk: 10 },
  { at: "11:33", stay: 60, name: "쿠로몬시장", theme: "food", walk: 6 },
  { at: "12:43", stay: 60, name: "도톤보리", theme: "sight", walk: 10 },
] as const;
const THEME_KO = { sight: "관광지", food: "맛집" } as const;

function open() {
  opener = document.activeElement as HTMLElement | null;
  const d = dlg.value!;
  if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", "");
}
function close() {
  const d = dlg.value!;
  if (typeof d.close === "function") d.close(); else d.removeAttribute("open");
}
function onClose() { opener?.focus?.(); } // 닫으면 연 버튼으로 초점을 돌려준다(접근성 M8)
function fill() { emit("fill"); close(); }
defineExpose({ open });
</script>

<template>
  <dialog ref="dlg" class="example" aria-labelledby="ex-title" data-testid="example" @close="onClose">
    <h2 id="ex-title">예시 루트</h2>
    <p class="sub">난바에서 출발하는 반나절 예시예요.</p>
    <ol class="tl">
      <li class="stop"><span class="tm">10:00</span><span class="rail"><span class="stopno startno">출발</span></span>
        <span class="body"><span class="pname">난바역</span></span></li>
      <template v-for="(s, i) in STOPS" :key="s.name">
        <li class="leg"><span /><span class="line" /><span class="what">도보 {{ s.walk }}분</span></li>
        <li class="stop">
          <span class="tm">{{ s.at }}<small>{{ s.stay }}분</small></span>
          <span class="rail" :class="{ end: i === STOPS.length - 1 }"><span class="stopno">{{ i + 1 }}</span></span>
          <span class="body"><span class="pname">{{ s.name }}</span> <span class="tag" :class="`t-${s.theme}`">{{ THEME_KO[s.theme] }}</span></span>
        </li>
      </template>
    </ol>
    <div class="row2">
      <button type="button" class="btn1" data-testid="example-fill" @click="fill">이 조건으로 채우기</button>
      <button type="button" class="btn2" @click="close">닫기</button>
    </div>
  </dialog>
</template>
