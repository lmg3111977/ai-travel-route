<script setup lang="ts">
import { computed } from "vue";
import { DISCLAIMER, buildTimeline, placeMapsUrl, sameFocus, type Leg, type MapFocus, type RouteState } from "@ai-travel/core";

const props = defineProps<{
  state: RouteState; startTime: string; startLabel: string; conditions: string; changedId: string | null;
  replacing: string | null; replaceError: string; seenCount: number; againDisabled: boolean; focus: MapFocus | null;
  // L7 의견: 이 추천에 저장된 표·안내 한 줄·보내는 중, 첫 결과 뒤 묻기 창(ask = 묻는 중, thanks = 답한 뒤 잠깐)
  vote: Vote | null; voteMsg: string; voting: boolean; prompt: "ask" | "thanks" | null;
}>();
type Vote = "like" | "dislike";
const emit = defineEmits<{
  back: []; again: []; resetSeen: []; replace: [id: string]; focus: [f: MapFocus];
  vote: [kind: Vote]; report: [p: { id: string; name_ko: string }]; closePrompt: [];
}>();
/** 카드를 누르면 지도 강조. 카드 안의 링크·버튼(길찾기·구글 지도·바꾸기)은 제 일만 한다. */
function pick(e: Event, f: MapFocus) {
  if (!(e.target as Element).closest("a, button")) emit("focus", f);
}

const THEME_KO = { sight: "관광지", food: "맛집", cafe: "카페" } as const;
const BADGE_KO = { community_pick: "일관갤 추천", lesser_known: "덜 알려진 곳" } as const;
const REMOVED_KO = { closed: "영업하지 않아 뺐어요", time: "시간이 모자라 뺐어요" } as const;

const rows = computed(() => buildTimeline(props.state, props.startTime));
/** 정거장 아래로 이어지는 선의 모양: 다음 구간이 전철 추정이면 점선, 마지막 정거장은 선 없음. */
function railAfter(i: number) {
  const next = rows.value[i + 1];
  return next?.kind === "leg" ? (next.leg.mode === "transit_est" ? "est" : "") : "end";
}
const endTime = computed(() => {
  const last = rows.value.at(-1);
  return last?.kind === "stop" ? last.depart : "";
});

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
   <div class="panel-scroll">
    <a href="/" class="home">AI 여행 루트</a>
    <h2 class="route-head" data-testid="status">
      루트 · {{ state.places.length }}곳<span v-if="endTime" class="num"> · {{ startTime }}–{{ endTime }}</span>
    </h2>
    <p class="route-cond" data-testid="route-cond">{{ conditions }}</p>
    <div v-if="state.fallback" class="notice" role="status" data-testid="fallback">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">AI 없이 고른 결과예요</p>
        <p class="notice-detail">AI가 답을 주지 못해 조건과 거리로만 골랐어요. 그래서 한 줄 소개가 짧아요. [다시 추천]으로 다시 받아 볼 수 있어요.</p></div>
    </div>
    <div v-if="state.noteUnused" class="notice" role="status" data-testid="note-unused">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">적어 주신 '하고 싶은 것'을 장소 후보를 모을 때는 반영하지 못했어요</p>
        <p class="notice-detail">AI가 장소를 고르고 소개를 쓸 때는 참고했어요.</p></div>
    </div>
    <p v-if="replaceError" class="status error" role="alert" data-testid="replace-error">{{ replaceError }}</p>

    <ol class="tl" data-testid="timeline">
      <template v-for="(r, i) in rows" :key="i">
        <li v-if="r.kind === 'start'" class="stop">
          <span class="tm">{{ r.time }}</span>
          <span class="rail" :class="railAfter(i)"><span class="stopno startno">출발</span></span>
          <span class="body"><span class="pname">{{ startLabel }}</span></span>
        </li>
        <li v-else-if="r.kind === 'leg'" class="leg" data-testid="leg" data-focus tabindex="0"
            :class="{ est: r.leg.mode === 'transit_est', selected: sameFocus(focus, { kind: 'leg', to: r.leg.to }) }"
            @click="pick($event, { kind: 'leg', to: r.leg.to })" @keydown.enter.self="pick($event, { kind: 'leg', to: r.leg.to })"
            @keydown.space.self.prevent="pick($event, { kind: 'leg', to: r.leg.to })">
          <span />
          <span class="line" />
          <span class="what">
            <span>{{ legText(r.leg) }}</span>
            <span v-if="r.leg.estimated" class="tag t-est" data-testid="estimate-badge">추정</span>
            <a v-if="r.leg.maps_url" :href="r.leg.maps_url" target="_blank" rel="noopener" data-testid="leg-link">
              {{ r.leg.mode === "transit_est" ? "대중교통 길찾기" : "길찾기" }}</a>
          </span>
        </li>
        <li v-else class="stop" data-testid="place-card" data-focus tabindex="0"
            :class="{ selected: sameFocus(focus, { kind: 'place', id: r.place.id }), changed: r.place.id === changedId }"
            @click="pick($event, { kind: 'place', id: r.place.id })" @keydown.enter.self="pick($event, { kind: 'place', id: r.place.id })"
            @keydown.space.self.prevent="pick($event, { kind: 'place', id: r.place.id })">
          <span class="tm">{{ r.arrive }}<small>{{ r.stayMin }}분</small></span>
          <span class="rail" :class="railAfter(i)"><span class="stopno">{{ r.index }}</span></span>
          <div class="body">
            <div class="pname">{{ r.place.name_ko }}<small lang="ja">{{ r.place.name_local }}</small></div>
            <div class="tags">
              <span v-if="r.place.id === changedId" class="tag t-new">변경함</span>
              <span class="tag" :class="`t-${r.place.theme}`">{{ THEME_KO[r.place.theme] }}</span>
              <span v-for="b in r.place.badges" :key="b" class="tag t-note">{{ BADGE_KO[b] }}</span>
              <span v-if="r.place.closed_unknown" class="tag t-warn">휴무일 미확인</span>
            </div>
            <p v-if="r.intro" class="intro">{{ r.intro.text }}</p>
            <a v-if="r.intro?.attribution" class="src" :href="r.intro.attribution.url" target="_blank" rel="noopener">
              출처 위키보이지({{ r.intro.attribution.license }}, 변경함)</a>
            <div class="meta">{{ r.arrive }}–{{ r.depart }} · 영업시간 미확인<span v-if="r.place.price_band === null"> · 가격 미확인</span></div>
            <div class="acts">
              <a class="act" :href="placeMapsUrl(r.place)" target="_blank" rel="noopener" data-testid="place-map">구글 지도<span class="sr">에서 열기(새 창)</span></a>
              <button type="button" class="act" data-testid="replace" :disabled="!!replacing || !state.recId"
                      @click="$emit('replace', r.place.id)">{{ replacing === r.place.id ? "바꾸는 중…" : "다른 곳으로 바꾸기" }}</button>
              <!-- 세 링크는 줄 폭(1440 약 236px·375 약 205px)에 한 줄로 안 들어가 신고는 늘 둘째 줄에 둔다(명세 결과.md 3절 "카드 링크 셋") -->
              <span class="acts-break" aria-hidden="true" />
              <button type="button" class="act" data-testid="report" :disabled="!state.recId"
                      @click="$emit('report', { id: r.place.id, name_ko: r.place.name_ko })">정보가 틀렸어요</button>
            </div>
          </div>
        </li>
      </template>
    </ol>

    <div v-if="state.removed.length" class="notice" data-testid="removed">
      <p class="notice-head">뺀 곳</p>
      <div class="notice-body">
        <p v-for="r in state.removed" :key="r.id" class="notice-detail">{{ r.name_ko }} — {{ REMOVED_KO[r.reason] }}</p>
      </div>
    </div>

    <!-- L7 의견(D-061 좋아요 비율): rec마다 한 표, 다시 누르면 나중 표로 바뀐다 -->
    <section class="vote" aria-labelledby="vote-h" data-testid="vote">
      <h3 id="vote-h" class="vote-h">이 루트 어때요?</h3>
      <div class="vote-btns">
        <button type="button" class="vote-btn" data-testid="vote-like" :aria-pressed="vote === 'like'"
                :disabled="voting || !state.recId" @click="$emit('vote', 'like')">좋아요</button>
        <button type="button" class="vote-btn" data-testid="vote-dislike" :aria-pressed="vote === 'dislike'"
                :disabled="voting || !state.recId" @click="$emit('vote', 'dislike')">아쉬워요</button>
      </div>
      <p class="note" role="status" data-testid="vote-msg">{{ voteMsg }}</p>
    </section>

    <p class="note" data-testid="disclaimer">{{ DISCLAIMER }}</p>
    <p class="sources" data-testid="sources">
      장소 정보: 위키보이지(CC BY-SA 4.0, 변경함) · Overture Maps · 일관갤 지도.
      지도(기본 이미지·상세 지도)와 도보 시간·경로: Google. 전철 시간은 주로 가까운 역 위치(<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>)로 어림한 값이라 "추정"으로 표시해요.
    </p>
    <slot name="footer" />
   </div>
   <!-- 아래 고정 띠(D-059 ④): 타임라인이 길어도 [다시 추천]·[조건 바꾸기]가 보인다. 사람 확인 위젯은 주 버튼 바로 위(D-048 ⑯) -->
   <div class="actbar" data-testid="actbar">
    <!-- 첫 결과 뒤 한 번 묻기(L7): 띠 안에 들어가 결과를 가리지 않고, 초점을 빼앗지 않는다 -->
    <section v-if="prompt" class="fb-prompt" aria-label="의견 묻기" data-testid="fb-prompt">
      <template v-if="prompt === 'ask'">
        <p class="fb-q">이 루트 어때요?</p>
        <div class="vote-btns">
          <button type="button" class="vote-btn" data-testid="fb-like" :disabled="voting" @click="$emit('vote', 'like')">좋아요</button>
          <button type="button" class="vote-btn" data-testid="fb-dislike" :disabled="voting" @click="$emit('vote', 'dislike')">아쉬워요</button>
        </div>
        <p v-if="voteMsg && !vote" class="fb-err" role="alert">{{ voteMsg }}</p>
      </template>
      <p v-else class="fb-q" role="status">{{ voteMsg }}</p>
      <button type="button" class="fb-close" aria-label="의견 묻기 닫기" data-testid="fb-close" @click="$emit('closePrompt')">✕</button>
    </section>
    <slot name="check" />
    <div class="btns">
      <button type="button" class="btn1" data-testid="again" :disabled="againDisabled" @click="$emit('again')">다시 추천</button>
      <button type="button" class="btn2" data-testid="back" @click="$emit('back')">조건 바꾸기</button>
    </div>
    <p v-if="seenCount" class="note" data-testid="seen-count">본 장소 {{ seenCount }}곳은 빼고 추천해요 ·
      <button type="button" class="linklike" data-testid="reset-seen" @click="$emit('resetSeen')">본 장소도 다시 추천받기</button></p>
   </div>
  </section>
</template>

<style scoped>
/* 카드 링크 줄 나눔: 다음 링크를 둘째 줄 맨 앞으로 보낸다(높이 0, 읽기 대상 아님) */
.acts-break { flex-basis: 100%; height: 0; }
</style>
