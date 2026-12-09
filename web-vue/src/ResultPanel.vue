<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { COMMENT_NOTE_MAX, DISCLAIMER, THANKS_TEXT, buildTimeline, mustVisitClosedNotice, mustVisitUnmatchedNotice, placeMapsUrl, relaxedNotice, sameFocus, type Leg, type MapFocus, type Range, type RouteState } from "@ai-travel/core";
import StarRating from "./StarRating.vue";

const props = defineProps<{
  // startLabel: 서버가 고른 출발점 이름(없으면 null = 출발 줄 없음) · tripDate: 여행 날짜 YYYY-MM-DD(휴무 요일 비교)
  state: RouteState; startLabel: string | null; tripDate: string; conditions: string; range: Range; changedId: string | null;
  replacing: string | null; replaceError: string; replaceErrorId: string | null; replaceMsg: string; seenCount: number; againDisabled: boolean; focus: MapFocus | null;
  // L7 별점: 고른 별(0 = 아직)·단계(idle 고르는 중 → sending → thanks 감사 문구 → leaving 내려감 → done 사라짐)·
  // 오류 안내 한 줄, 첫 결과 뒤 묻기 창을 띄웠는지
  stars: number; fb: FbPhase; voteMsg: string; prompt: boolean;
  // 별점 3점 이하 글 의견 창: 단계·쓰는 글·오류 안내 한 줄
  comment: CommentPhase; commentText: string; commentMsg: string;
}>();
type FbPhase = "idle" | "sending" | "thanks" | "leaving" | "done";
type CommentPhase = "off" | "idle" | "sending" | "thanks" | "leaving";
const emit = defineEmits<{
  back: []; again: []; resetSeen: []; replace: [id: string]; focus: [f: MapFocus];
  stars: [v: number]; rate: []; report: [p: { id: string; name_ko: string }]; closePrompt: [];
  commentText: [v: string]; sendComment: []; closeComment: [];
}>();
const asking = computed(() => props.fb === "idle" || props.fb === "sending");
/** 카드 아무 곳이나 누르면 지도 강조(마우스·터치). 카드 안의 링크·버튼(길찾기·구글 지도·바꾸기)은 제 일만 한다.
 * 키보드·화면 읽기는 카드 안 고르기 버튼(data-testid="pick", aria-pressed)으로 같은 일을 한다(감사 A9). */
function pick(e: Event, f: MapFocus) {
  if (!(e.target as Element).closest("a, button")) emit("focus", f);
}

// 감사 A7: 결과로 바뀌면 누른 버튼·대기 제목이 사라져 초점이 BODY로 떨어진다 → 결과 머리로
const head = ref<HTMLElement>();
const againBtn = ref<HTMLButtonElement>();
const lost = () => !document.activeElement || document.activeElement === document.body;
onMounted(() => { if (lost()) head.value?.focus(); });
// 별점을 제출하면 별·[제출하기]가 사라지고, 묻기 창을 [닫기]로 닫아도 사라진다 → 띠의 [다시 추천]으로(초점을 잃은 경우만)
watch([asking, () => props.prompt], async ([ask, open]) => {
  await nextTick();
  if (lost() && (!ask || !open) && props.comment === "off") againBtn.value?.focus();
});
// 글 의견 창이 열리면 글 칸으로(제출한 별점 버튼이 사라져 초점이 BODY로 떨어지므로), 닫히면 [다시 추천]으로
const commentBox = ref<HTMLTextAreaElement>();
watch(() => props.comment, async (now, before) => {
  await nextTick();
  if (now === "idle" && before === "off") commentBox.value?.focus();
  else if (now === "off" && lost()) againBtn.value?.focus();
});

const THEME_KO = { sight: "관광지", food: "맛집", cafe: "카페" } as const;
const BADGE_KO = { community_pick: "일관갤 추천", lesser_known: "덜 알려진 곳" } as const;
// 옛 백엔드(P1c 전)는 reason "time"도 보낸다(프론트 먼저 배포) — 모르는 사유는 "루트에서 뺐어요"
const REMOVED_KO = { closed: "영업하지 않아 뺐어요" } as const;

const rows = computed(() => buildTimeline(props.state));
const relaxed = computed(() => relaxedNotice(props.state.relaxed, props.range, props.state.places.length));
const mvUnmatched = computed(() => mustVisitUnmatchedNotice(props.state.mustVisitUnmatched));
const mvClosed = computed(() => mustVisitClosedNotice(props.state.mustVisitClosed, props.tripDate));
/** 정거장 아래(머무는 동안) 선: 다음에 이동 구간이 있으면 가는 회색 선, 마지막 정거장은 선 없음. 이동 모양은 구간 줄이 그린다. */
function railAfter(i: number) {
  return rows.value[i + 1]?.kind === "leg" ? "" : "end";
}

function distance(m: number) {
  return m >= 1000 ? `${(m / 1000).toFixed(1)}km` : `${m}m`;
}
function legText(l: Leg) {
  if (l.mode === "transit_est") return `대중교통 약 ${l.minutes}분 · ${distance(l.meters)}`;
  return `도보 ${l.estimated ? "약 " : ""}${l.minutes}분 · ${distance(l.meters)}`;
}
</script>

<template>
  <section class="result" data-testid="result">
   <div class="panel-scroll">
    <a href="/" class="home">AI 여행 루트</a>
    <h2 ref="head" class="route-head" tabindex="-1" data-testid="status">
      루트 · {{ state.places.length }}곳
    </h2>
    <p class="route-cond" data-testid="route-cond">{{ conditions }}</p>
    <div v-if="state.fallback" class="notice" role="status" data-testid="fallback">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">AI 없이 고른 결과예요</p>
        <p class="notice-detail">AI가 답을 주지 못해 조건과 거리로만 골랐어요. 그래서 한 줄 소개가 짧아요. [다시 추천]으로 다시 받아 볼 수 있어요.</p></div>
    </div>
    <!-- 안내 띠 순서(결과.md 5절): AI 없이 → 꼭 갈 곳 못 찾음 → 꼭 갈 곳 휴무 → 메모 → 완화. 모두 파란 안내 띠 -->
    <div v-if="mvUnmatched" class="notice mv-notice" role="status" data-testid="mv-unmatched">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">{{ mvUnmatched.title }}</p>
        <p v-if="mvUnmatched.items.length === 1" class="notice-detail">{{ mvUnmatched.items[0] }}</p>
        <ul v-else class="notice-list"><li v-for="l in mvUnmatched.items" :key="l" class="notice-detail">{{ l }}</li><li
          v-if="mvUnmatched.more" class="notice-detail" data-testid="mv-unmatched-more">외 {{ mvUnmatched.more }}곳</li></ul>
        <p class="notice-detail">{{ mvUnmatched.detail }}</p>
        <div class="relax"><button type="button" class="relax-btn" data-testid="mv-unmatched-back" @click="$emit('back')">조건 바꾸기</button></div></div>
    </div>
    <div v-if="mvClosed" class="notice mv-notice" role="status" data-testid="mv-closed">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">{{ mvClosed.title }}</p>
        <p v-if="mvClosed.items.length === 1" class="notice-detail">{{ mvClosed.items[0] }}</p>
        <ul v-else class="notice-list"><li v-for="l in mvClosed.items" :key="l" class="notice-detail">{{ l }}</li></ul>
        <p class="notice-detail">{{ mvClosed.detail }}</p></div>
    </div>
    <div v-if="state.noteUnused" class="notice" role="status" data-testid="note-unused">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">적어 주신 '하고 싶은 것'을 장소 후보를 모을 때는 반영하지 못했어요</p>
        <p class="notice-detail">AI가 장소를 고르고 소개를 쓸 때는 참고했어요.</p></div>
    </div>
    <!-- P2 완화 안내: 서버가 후보 부족으로 조건을 풀었을 때만. 알림(파란 띠)이라 경고 노랑이 아니고, 초점은 옮기지 않는다 -->
    <div v-if="relaxed" class="notice" role="status" data-testid="relaxed">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">{{ relaxed.title }}</p>
        <ul class="notice-list"><li v-for="l in relaxed.lines" :key="l" class="notice-detail">{{ l }}</li></ul>
        <div class="relax"><button type="button" class="relax-btn" data-testid="relaxed-back" @click="$emit('back')">조건 바꾸기</button></div></div>
    </div>
    <p class="sr" role="status" data-testid="replace-status">{{ replaceMsg }}</p>

    <ol class="tl" data-testid="timeline">
      <template v-for="(r, i) in rows" :key="i">
        <template v-if="r.kind === 'start'">
          <li v-if="startLabel" class="stop" data-testid="start-row">
            <span class="rail" :class="railAfter(i)"><span class="stopno startno">출발</span></span>
            <span class="body"><span class="pname">{{ startLabel }}</span></span>
          </li>
        </template>
        <li v-else-if="r.kind === 'leg'" class="leg" data-testid="leg" data-focus
            :class="{ est: r.leg.mode === 'transit_est', selected: sameFocus(focus, { kind: 'leg', to: r.leg.to }) }"
            @click="pick($event, { kind: 'leg', to: r.leg.to })">
          <span class="line" />
          <span class="what">
            <button type="button" class="pick" data-testid="pick" :aria-pressed="sameFocus(focus, { kind: 'leg', to: r.leg.to })"
                    @click="emit('focus', { kind: 'leg', to: r.leg.to })">{{ legText(r.leg) }}<span class="sr"> 구간 지도에서 보기</span></button>
            <span v-if="r.leg.estimated" class="tag t-est" data-testid="estimate-badge">추정</span>
            <a v-if="r.leg.maps_url" :href="r.leg.maps_url" target="_blank" rel="noopener" data-testid="leg-link">
              {{ r.leg.mode === "transit_est" ? "대중교통 길찾기" : "길찾기" }}<span class="sr">(새 창)</span></a>
          </span>
        </li>
        <li v-else class="stop" data-testid="place-card" data-focus :data-place="r.place.id"
            :class="{ selected: sameFocus(focus, { kind: 'place', id: r.place.id }), changed: r.place.id === changedId }"
            @click="pick($event, { kind: 'place', id: r.place.id })">
          <span class="rail" :class="railAfter(i)"><span class="stopno">{{ r.index }}</span></span>
          <div class="body">
            <button type="button" class="pname pick" data-testid="pick" :aria-pressed="sameFocus(focus, { kind: 'place', id: r.place.id })"
                    @click="emit('focus', { kind: 'place', id: r.place.id })">{{ r.place.name_ko }}<small lang="ja">{{ r.place.name_local }}</small><span
                    class="sr"> 지도에서 보기</span></button>
            <div class="tags">
              <span v-if="r.place.id === changedId" class="tag t-new">변경함</span>
              <span class="tag" :class="`t-${r.place.theme}`">{{ THEME_KO[r.place.theme] }}</span>
              <span v-for="b in r.place.badges" :key="b" class="tag t-note">{{ BADGE_KO[b] }}</span>
              <span v-if="r.place.closed_unknown" class="tag t-warn">휴무일 미확인</span>
            </div>
            <p v-if="r.intro" class="intro">{{ r.intro.text }}</p>
            <a v-if="r.intro?.attribution" class="src" :href="r.intro.attribution.url" target="_blank" rel="noopener">
              출처 위키보이지({{ r.intro.attribution.license }}, 변경함)<span class="sr">(새 창)</span></a>
            <div class="meta">영업시간 미확인<span v-if="r.place.price_band === null"> · 가격 미확인</span></div>
            <div class="acts">
              <a class="act" :href="placeMapsUrl(r.place)" target="_blank" rel="noopener" data-testid="place-map">구글 지도<span class="sr">에서 열기(새 창)</span></a>
              <button type="button" class="act" data-testid="replace" :disabled="!!replacing || !state.recId"
                      @click="$emit('replace', r.place.id)">{{ replacing === r.place.id ? "바꾸는 중…" : "다른 곳으로 바꾸기" }}</button>
              <!-- 세 링크는 줄 폭(1440 약 236px·375 약 205px)에 한 줄로 안 들어가 신고는 늘 둘째 줄에 둔다(명세 결과.md 3절 "카드 링크 셋") -->
              <span class="acts-break" aria-hidden="true" />
              <button type="button" class="act" data-testid="report" :disabled="!state.recId"
                      @click="$emit('report', { id: r.place.id, name_ko: r.place.name_ko })">정보가 틀렸어요</button>
            </div>
            <p v-if="replaceError && replaceErrorId === r.place.id" class="status error" role="alert" data-testid="replace-error">{{ replaceError }}</p>
          </div>
        </li>
      </template>
    </ol>

    <div v-if="state.removed.length" class="notice" data-testid="removed">
      <p class="notice-head">뺀 곳</p>
      <div class="notice-body">
        <p v-for="r in state.removed" :key="r.id" class="notice-detail">{{ r.name_ko }} — {{ REMOVED_KO[r.reason] ?? "루트에서 뺐어요" }}</p>
      </div>
    </div>

    <!-- 감사 문구 읽어 주기는 여기 한 곳(묻기 창의 문구는 보이기만, 늘 있는 상태 칸이라야 화면 읽기가 바뀐 글을 읽음) -->
    <p class="sr" role="status">{{ fb === "thanks" || comment === "thanks" ? THANKS_TEXT : "" }}</p>

    <p class="note" data-testid="disclaimer">{{ DISCLAIMER }}</p>
    <!-- 바닥 한 줄: 링크(App이 넣음) 바로 뒤에 출처 안내를 이어 붙여 따로 문단을 두지 않는다(2026-12-09 민규, 문구는 그대로) -->
    <footer class="footer" data-testid="result-footer"><slot name="footer" /> ·
      <span class="sources" data-testid="sources">장소 정보: 위키보이지(CC BY-SA 4.0, 변경함) · Overture Maps · 일관갤 지도.
      지도(기본 이미지·상세 지도)와 도보 시간·경로: Google. 대중교통 시간은 주로 가까운 역 위치(<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors<span class="sr">(새 창)</span></a>)로 어림한 값이라 "추정"으로 표시해요.</span></footer>
   </div>
   <!-- 아래 고정 띠(D-059 ④): 타임라인이 길어도 [다시 추천]·[조건 바꾸기]가 보인다. 사람 확인 위젯은 주 버튼 바로 위(D-048 ⑯) -->
   <div class="actbar" data-testid="actbar">
    <!-- 첫 결과 뒤 한 번 묻기(L7): 띠 안에 들어가 결과를 가리지 않고, 초점을 빼앗지 않는다 -->
    <section v-if="prompt && fb !== 'done'" class="fb-prompt" aria-label="의견 묻기" data-testid="fb-prompt">
      <template v-if="asking">
        <p class="fb-q">이 루트 어때요?</p>
        <button type="button" class="fb-close" aria-label="의견 묻기 닫기" data-testid="fb-close" @click="$emit('closePrompt')">✕</button>
        <div class="rate-row">
          <StarRating :model-value="stars" label="이 루트 별점" :disabled="fb === 'sending'" @update:model-value="$emit('stars', $event)" />
          <button type="button" class="vote-btn" data-testid="fb-submit" :disabled="!stars"
                  :aria-disabled="fb === 'sending'" @click="$emit('rate')">제출하기</button>
        </div>
        <p v-if="voteMsg" class="fb-err" role="alert">{{ voteMsg }}</p>
      </template>
      <p v-else class="thanks" :class="{ leaving: fb === 'leaving' }" aria-hidden="true" data-testid="fb-thanks">{{ THANKS_TEXT }}</p>
    </section>
    <!-- 별점 3점 이하: 별점이 저장된 뒤 열리는 글 의견 창(글은 500자까지, 건너뛰어도 별점은 남는다) -->
    <section v-if="comment !== 'off'" class="fb-prompt" aria-label="아쉬운 점 쓰기" data-testid="fb-comment">
      <template v-if="comment === 'idle' || comment === 'sending'">
        <p class="fb-q">아쉬운 점을 알려 주세요</p>
        <button type="button" class="fb-close" aria-label="아쉬운 점 쓰기 닫기" data-testid="fb-comment-close" @click="$emit('closeComment')">✕</button>
        <textarea ref="commentBox" class="fb-text" data-testid="fb-comment-text" aria-label="아쉬운 점" :maxlength="COMMENT_NOTE_MAX" rows="3"
                  placeholder="무엇이 아쉬웠나요? 이름·연락처는 적지 말아 주세요." :value="commentText"
                  @input="$emit('commentText', ($event.target as HTMLTextAreaElement).value)" />
        <div class="rate-row">
          <span class="fb-count" data-testid="fb-comment-count">{{ commentText.length }}/{{ COMMENT_NOTE_MAX }}</span>
          <button type="button" class="vote-btn" data-testid="fb-comment-send" :disabled="!commentText.trim()"
                  :aria-disabled="comment === 'sending'" @click="$emit('sendComment')">보내기</button>
        </div>
        <p v-if="commentMsg" class="fb-err" role="alert">{{ commentMsg }}</p>
      </template>
      <p v-else class="thanks" :class="{ leaving: comment === 'leaving' }" aria-hidden="true" data-testid="fb-comment-thanks">{{ THANKS_TEXT }}</p>
    </section>
    <slot name="check" />
    <div class="btns">
      <button ref="againBtn" type="button" class="btn1" data-testid="again" :disabled="againDisabled" @click="$emit('again')">다시 추천</button>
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
/* 꼭 갈 곳 안내 띠: 긴 장소 이름·검색어도 375에서 넘치지 않게 */
.mv-notice { overflow-wrap: anywhere; }
.mv-notice .notice-detail + .notice-detail, .mv-notice .notice-list + .notice-detail { margin-top: var(--space-xs); }
</style>
