<script setup lang="ts">
import { ref } from "vue";

// 예시 루트 창(D-054: 누를 때만 보임). 결과 타임라인과 같은 칸(D-059 ②: 왼쪽 = 도착 시각 + 머무는 시간).
// D-066 ④: 조건 요약 한 줄 + 동선 그림(직접 그린 고정 그림, 구글 호출·저장 없음 D-025) + 장소마다 한 줄 소개(D-004).
// 장소·시각·그림 좌표는 예시 값이다(시안 v5·v6). 소개는 장소 종류 수준의 말만 쓴다(지어낸 사실 없이).
// [이 조건으로 채우기] = 반나절·난바·관광지+맛집(날짜는 그대로).
const emit = defineEmits<{ fill: [] }>();
const dlg = ref<HTMLDialogElement>();
let opener: HTMLElement | null = null;

const START = { at: "10:00", name: "난바역", x: 132, y: 130 };
const STOPS = [
  { at: "10:12", stay: 20, name: "난바 야사카 신사", theme: "sight", walk: 12, intro: "역에서 걸어서 들르기 좋은 동네 신사", x: 70, y: 116 },
  { at: "10:42", stay: 45, name: "센니치마에 도구야스지 상점가", theme: "sight", walk: 10, intro: "주방 도구 가게가 모여 있는 상점가", x: 186, y: 110 },
  { at: "11:33", stay: 60, name: "쿠로몬시장", theme: "food", walk: 6, intro: "먹거리 가게가 줄지어 있는 시장", x: 248, y: 90 },
  { at: "12:43", stay: 60, name: "도톤보리", theme: "sight", walk: 10, intro: "물길을 따라 간판과 가게가 늘어선 번화가", x: 162, y: 54 },
] as const;
const THEME_KO = { sight: "관광지", food: "맛집" } as const;
const SUMMARY = "반나절 · 난바 출발 · 관광지, 맛집"; // 결과 화면 머리 조건 요약과 같은 모양(도시·날짜는 뺌)
// 그림 배경: 가로·세로 길 몇 개와 물길 하나(지도 이미지가 아니라 장식 없는 바탕)
const STREETS = [[0, 40, 320, 30], [0, 86, 320, 80], [0, 140, 320, 150], [60, 0, 80, 180], [150, 0, 140, 180], [230, 0, 250, 180], [290, 0, 300, 180]];
const PATH = [START, ...STOPS].map((p) => `${p.x},${p.y}`).join(" ");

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
    <p class="sub">{{ SUMMARY }}</p>
    <div class="exmap">
      <!-- 아래 시간표와 같은 내용이라 읽기 도구에는 숨긴다 -->
      <svg viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice" aria-hidden="true" data-testid="example-map">
        <path class="river" d="M0 66 C80 60 160 70 320 58" />
        <line v-for="(l, i) in STREETS" :key="i" class="street" :x1="l[0]" :y1="l[1]" :x2="l[2]" :y2="l[3]" />
        <polyline class="path" :points="PATH" />
        <g v-for="(s, i) in STOPS" :key="s.name" class="pin">
          <circle :cx="s.x" :cy="s.y" r="10" />
          <text :x="s.x" :y="s.y" text-anchor="middle" dominant-baseline="central">{{ i + 1 }}</text>
        </g>
        <g class="start">
          <rect :x="START.x - 15" :y="START.y - 10" width="30" height="20" rx="4" />
          <text :x="START.x" :y="START.y" text-anchor="middle" dominant-baseline="central">출발</text>
        </g>
      </svg>
    </div>
    <ol class="tl">
      <li class="stop"><span class="tm">{{ START.at }}</span><span class="rail"><span class="stopno startno">출발</span></span>
        <span class="body"><span class="pname">{{ START.name }}</span></span></li>
      <template v-for="(s, i) in STOPS" :key="s.name">
        <li class="leg"><span /><span class="line" /><span class="what">도보 {{ s.walk }}분</span></li>
        <li class="stop">
          <span class="tm">{{ s.at }}<small>{{ s.stay }}분</small></span>
          <span class="rail" :class="{ end: i === STOPS.length - 1 }"><span class="stopno">{{ i + 1 }}</span></span>
          <span class="body"><span class="pname">{{ s.name }}</span> <span class="tag" :class="`t-${s.theme}`">{{ THEME_KO[s.theme] }}</span>
            <span class="intro">{{ s.intro }}</span></span>
        </li>
      </template>
    </ol>
    <div class="row2">
      <button type="button" class="btn1" data-testid="example-fill" @click="fill">이 조건으로 채우기</button>
      <button type="button" class="btn2" @click="close">닫기</button>
    </div>
  </dialog>
</template>
