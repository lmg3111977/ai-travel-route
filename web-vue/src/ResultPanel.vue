<script setup lang="ts">
import { computed } from "vue";
import { buildTimeline, placeMapsUrl, sameFocus, type Leg, type MapFocus, type RouteState } from "@ai-travel/core";

const props = defineProps<{
  state: RouteState; startTime: string; startLabel: string;
  replacing: string | null; replaceError: string; seenCount: number; againDisabled: boolean; focus: MapFocus | null;
}>();
const emit = defineEmits<{ back: []; again: []; resetSeen: []; replace: [id: string]; focus: [f: MapFocus] }>();
/** 카드를 누르면 지도 강조. 카드 안의 링크·버튼(길찾기·구글 지도·바꾸기)은 제 일만 한다. */
function pick(e: Event, f: MapFocus) {
  if (!(e.target as Element).closest("a, button")) emit("focus", f);
}

const THEME_KO = { sight: "관광지", food: "맛집", cafe: "카페" } as const;
const BADGE_KO = { community_pick: "일관갤 추천", lesser_known: "덜 알려진 곳" } as const;
const REMOVED_KO = { closed: "영업하지 않아 뺐어요", time: "시간이 모자라 뺐어요" } as const;

const rows = computed(() => buildTimeline(props.state, props.startTime));

function distance(m: number) {
  return m >= 1000 ? `${(m / 1000).toFixed(1)}km` : `${m}m`;
}
function legText(l: Leg) {
  if (l.mode === "transit_est") return `전철 약 ${l.minutes}분 · ${distance(l.meters)}`;
  return `도보 ${l.estimated ? "약 " : ""}${l.minutes}분 · ${distance(l.meters)}`;
}
</script>

<template>
  <section class="result" data-testid="result">
    <p class="status" data-testid="status">
      완료 ({{ state.places.length }}곳)<span v-if="state.fallback"> · AI 없이 고른 결과예요</span>
    </p>
    <p v-if="state.noteUnused" class="status" data-testid="note-unused">적어 주신 '하고 싶은 것'을 장소 고르기에는 반영하지 못했어요.</p>
    <div class="again">
      <button type="button" class="primary" data-testid="again" :disabled="againDisabled" @click="$emit('again')">다시 추천</button>
      <span v-if="seenCount" data-testid="seen-count">본 장소 {{ seenCount }}곳은 빼고 추천해요 ·
        <button type="button" class="linklike" data-testid="reset-seen" @click="$emit('resetSeen')">본 장소 초기화</button></span>
    </div>
    <p v-if="replaceError" class="status error" data-testid="replace-error">{{ replaceError }}</p>

    <ol class="timeline" data-testid="timeline">
      <template v-for="(r, i) in rows" :key="i">
        <li v-if="r.kind === 'start'" class="tl-start">
          <span class="time">{{ r.time }}</span> 출발 · {{ startLabel }}
        </li>
        <li v-else-if="r.kind === 'leg'" class="tl-leg" data-testid="leg" data-focus tabindex="0"
            :class="{ dashed: r.leg.mode === 'transit_est', selected: sameFocus(focus, { kind: 'leg', to: r.leg.to }) }"
            @click="pick($event, { kind: 'leg', to: r.leg.to })" @keydown.enter.self="pick($event, { kind: 'leg', to: r.leg.to })"
            @keydown.space.self.prevent="pick($event, { kind: 'leg', to: r.leg.to })">
          {{ legText(r.leg) }}
          <span v-if="r.leg.estimated" class="badge est" data-testid="estimate-badge">추정</span>
          <a v-if="r.leg.maps_url" :href="r.leg.maps_url" target="_blank" rel="noopener" data-testid="leg-link">
            {{ r.leg.mode === "transit_est" ? "대중교통 길찾기" : "길찾기" }}</a>
        </li>
        <li v-else class="tl-stop card" data-testid="place-card" data-focus tabindex="0"
            :class="{ selected: sameFocus(focus, { kind: 'place', id: r.place.id }) }"
            @click="pick($event, { kind: 'place', id: r.place.id })" @keydown.enter.self="pick($event, { kind: 'place', id: r.place.id })"
            @keydown.space.self.prevent="pick($event, { kind: 'place', id: r.place.id })">
          <div class="name">
            <span class="num">{{ r.index }}</span>
            {{ r.place.name_ko }} <small>{{ r.place.name_local }}</small>
          </div>
          <div class="meta">
            <span class="time">{{ r.arrive }}–{{ r.depart }}</span>
            {{ THEME_KO[r.place.theme] }} · {{ r.stayMin }}분
            <span v-for="b in r.place.badges" :key="b" class="badge">{{ BADGE_KO[b] }}</span>
          </div>
          <div class="meta unknown">
            영업시간 미확인<span v-if="r.place.closed_unknown"> · 휴무일 미확인</span><span
              v-if="r.place.price_band === null"> · 가격 미확인</span>
          </div>
          <p v-if="r.intro" class="intro">
            {{ r.intro.text }}
            <a v-if="r.intro.attribution" :href="r.intro.attribution.url" target="_blank" rel="noopener">
              위키보이지({{ r.intro.attribution.license }}, 변경함)</a>
          </p>
          <a class="gmaps" :href="placeMapsUrl(r.place)" target="_blank" rel="noopener">구글 지도에서 열기</a>
          <button type="button" class="swap" data-testid="replace" :disabled="!!replacing || !state.recId"
                  @click="$emit('replace', r.place.id)">{{ replacing === r.place.id ? "바꾸는 중…" : "다른 곳으로 바꾸기" }}</button>
        </li>
      </template>
    </ol>

    <ul v-if="state.removed.length" class="removed">
      <li v-for="r in state.removed" :key="r.id"><s>{{ r.name_ko }}</s> — {{ REMOVED_KO[r.reason] }}</li>
    </ul>

    <p class="sources" data-testid="sources">
      장소 정보: 위키보이지(CC BY-SA 4.0, 변경함) · Overture Maps · 일관갤 지도.
      지도(기본 이미지·상세 지도)와 도보 시간·경로: Google. 전철 시간은 주로 가까운 역 위치(<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>)로 어림한 값이라 "추정"으로 표시해요.
    </p>
    <button type="button" data-testid="back" @click="$emit('back')">조건 바꾸기</button>
  </section>
</template>
