<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { COMMENT_NOTE_MAX, DISCLAIMER, RELAXED_CARD_HINT, THANKS_TEXT, buildTimeline, correctionTitle, fixText, dayCount, dayDate, dayPlaces, dayView, isCustomId, isMultiDay, japaneseLang, mustVisitClosedNotice, mustVisitUnmatchedNotice, placeMapsUrl, relaxedNotice, sameFocus, shortDate, type Banner, type Correction, type Leg, type MapFocus, type Range, type RouteState } from "@ai-travel/core";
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
  // P5 여러 날: tab = 지금 탭("all" = [전체] 탭, 숫자 = 그 일차) · reqCity = 요청 도시 코드 · cityNames = 도시 코드 → 이름(날마다 기준 도시가 다를 때 병기)
  tab?: "all" | number; reqCity?: string; cityNames?: Record<string, string>;
  // D-081: 방금 보낸 지도에서 고른 곳의 이름(찾지 못함 띠에서 그 줄을 알아봄)
  customSent?: string[];
  // 대중교통 [추정] 구간 보정(결과.md 5-1): banner = 배너 모양·수, hiding = 접히는 중(M9), desktop = 보정 가능한 기기, fixMsg = 화면 읽기 알림,
  // flash = 방금 바뀐 구간 줄(키), fixOf = 구간의 확정 값(없으면 null). 값은 App의 useTransitFix가 메모리에 둔다
  banner?: Banner; hiding?: boolean; desktop?: boolean; fixMsg?: string; flash?: string | null;
  fixOf?: (day: number | null, leg: Leg) => Correction | null;
}>();
type FbPhase = "idle" | "sending" | "thanks" | "leaving" | "done";
type CommentPhase = "off" | "idle" | "sending" | "thanks" | "leaving";
const emit = defineEmits<{
  back: []; again: []; resetSeen: []; replace: [id: string]; focus: [f: MapFocus];
  stars: [v: number]; rate: []; report: [p: { id: string; name_ko: string }]; closePrompt: [];
  commentText: [v: string]; sendComment: []; closeComment: [];
  tab: [t: "all" | number];
  fixOpen: [opener: HTMLElement, target?: { day: number | null; leg: Leg }]; fixDismiss: [];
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

// ───── P5 여러 날(결과.md 3·5절): 응답에 day가 있을 때만. 단일 루트는 아래 multi가 false라 지금 화면 그대로 ─────
const multi = computed(() => isMultiDay(props.state));
const days = computed(() => dayCount(props.state));
const curTab = computed<"all" | number>(() => props.tab ?? "all");
const curDay = computed(() => (multi.value && typeof curTab.value === "number" ? curTab.value : null));
/** 시간표·완화 안내가 보는 상태: 일차 탭이면 그날만 단일 루트 모양으로, 아니면 전체 상태 그대로. */
const view = computed(() => (curDay.value != null ? dayView(props.state, curDay.value) : props.state));
const dayRoute = computed(() => props.state.dayRoutes.find((d) => d.day === curDay.value));
const rows = computed(() => buildTimeline(view.value));
// 여러 날은 날짜별 안내(그날 route.relaxed·그날 장소 수)만 쓴다. 전역 done.relaxed(모든 날의 합)는 중복이라 쓰지 않는다
const relaxed = computed(() => multi.value
  ? (curDay.value != null ? relaxedNotice(view.value.relaxed, props.range, view.value.places.length) : null)
  : relaxedNotice(props.state.relaxed, props.range, props.state.places.length));
const TABS = computed<("all" | number)[]>(() => ["all", ...Array.from({ length: days.value }, (_, i) => i + 1)]);
const mdOf = (d: number) => shortDate(dayDate(props.tripDate, d));
const CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩";
const circled = (n: number) => CIRCLED[n - 1] ?? `(${n})`;
// 날짜별 색 점·핀 테두리 색: 1일차 = route, 2~7일차 = --color-day-N(core dayColor와 같은 값, tokens.css)
const dayVar = (d: number) => (d === 1 ? "var(--color-route)" : `var(--color-day-${((d - 2) % 6) + 2})`);
const dayInfo = (d: number) => {
  const v = dayView(props.state, d), r = props.state.dayRoutes.find((x) => x.day === d);
  const base = r?.baseCity && r.baseCity !== props.reqCity ? props.cityNames?.[r.baseCity] : undefined; // 요청 도시와 다른 기준 도시만 병기
  return { places: v.places, relaxed: !!r?.relaxed.length, start: r?.start?.name_ko ?? null,
    line: `${d}일차 · ${mdOf(d)} · ${v.places.length}곳${r?.start ? ` · ${r.start.name_ko} 출발` : ""}${base ? ` · ${base} 중심` : ""}` };
};
// 탭 바(WAI-ARIA tabs, 수동 활성화): ←/→/Home/End는 초점만, Enter·Space(버튼 클릭)로 고른다
const tabEls = ref<HTMLElement[]>([]);
const tabLocked = computed(() => !!props.replacing); // 바꾸는 중에는 다른 탭 비활성(응답이 다른 날 화면에 붙는 꼬임 방지)
const tabMsg = ref("");
function selectTab(t: "all" | number) {
  if (t === curTab.value || tabLocked.value) return;
  emit("tab", t);
}
function onTabKey(e: KeyboardEvent, i: number) {
  const n = TABS.value.length;
  const to = e.key === "ArrowRight" ? (i + 1) % n : e.key === "ArrowLeft" ? (i + n - 1) % n : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : -1;
  if (to < 0) return;
  e.preventDefault();
  tabEls.value[to]?.focus();
}
// 고른 탭이 보이게(탭 바 안에서만 가로 스크롤)
// 탭·요약 카드·[전체] 지도 핀 어느 경로로 바뀌든 알림을 읽는다(같은 추천 안에서 바뀔 때만: 새 추천이 탭을 [전체]로 되돌리는 건 읽지 않는다)
watch(curTab, async (t, old) => {
  if (multi.value && props.state.phase === "done" && old !== undefined) {
    tabMsg.value = t === "all" ? `전체 루트, ${days.value}일 총 ${props.state.places.length}곳`
      : `${t}일차 루트로 바꿨어요. ${dayPlaces(props.state, t).length}곳이에요.`;
  }
  await nextTick();
  tabEls.value[TABS.value.indexOf(curTab.value)]?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
});
const daySummary = ref<HTMLElement>();
/** [전체] 요약 카드: 그 일차 탭으로 바꾸고 초점은 그 일차 패널의 제목으로(바로 상세 확인·바꾸기). */
async function openDay(d: number) {
  if (tabLocked.value) return;
  selectTab(d);
  await nextTick();
  daySummary.value?.focus();
}
const mvUnmatched = computed(() => mustVisitUnmatchedNotice(props.state.mustVisitUnmatched, props.customSent ?? []));
const mvClosed = computed(() => mustVisitClosedNotice(props.state.mustVisitClosed, props.tripDate));
/** 정거장 아래(머무는 동안) 선: 다음에 이동 구간이 있으면 가는 회색 선, 마지막 정거장은 선 없음. 이동 모양은 구간 줄이 그린다. */
function railAfter(i: number) {
  return rows.value[i + 1]?.kind === "leg" ? "" : "end";
}

// ───── 대중교통 보정(결과.md 5-1) ─────
const keyOf = (l: Leg) => `${curDay.value ?? 0}|${l.from}|${l.to}`;
const fixedOf = (l: Leg) => (l.mode === "transit_est" ? props.fixOf?.(curDay.value, l) ?? null : null);
const canFix = (l: Leg) => !!props.desktop && l.mode === "transit_est" && l.estimated && !fixedOf(l) && props.state.phase === "done";
const nameOf = (id: string) => (id === "start" ? props.startLabel ?? "출발지" : view.value.places.find((p) => p.id === id)?.name_ko ?? id);
const detailOpen = ref<Record<string, boolean>>({});
watch(() => props.state.recId, () => { detailOpen.value = {}; });
/** 터치·모바일 안내 배너를 닫으면 배너가 사라져 초점이 BODY로 떨어진다 → DOM 순서상 다음 눌릴 곳(선택한 날짜 탭 → 시간표 첫 버튼 → 결과 머리)으로 */
watch(() => props.banner?.kind, async (now, old) => {
  if (old !== "touch" || now !== "none") return;
  await nextTick();
  if (!lost()) return;
  const el = root.value?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]') ?? root.value?.querySelector<HTMLElement>(".tl button") ?? head.value;
  el?.focus();
});
const root = ref<HTMLElement>();

function distance(m: number) {
  return m >= 1000 ? `${(m / 1000).toFixed(1)}km` : `${m}m`;
}
function legText(l: Leg) {
  if (l.mode === "transit_est") return `대중교통 약 ${l.minutes}분 · ${distance(l.meters)}`;
  return `도보 ${l.estimated ? "약 " : ""}${l.minutes}분 · ${distance(l.meters)}`;
}
</script>

<template>
  <section ref="root" class="result" data-testid="result">
   <div class="panel-scroll">
    <a href="/" class="home">AI 여행 루트</a>
    <h2 ref="head" class="route-head" tabindex="-1" data-testid="status">
      <template v-if="multi">루트 · {{ days }}일 · 총 {{ state.places.length }}곳</template><template v-else>루트 · {{ state.places.length }}곳</template>
    </h2>
    <p class="route-cond" data-testid="route-cond">{{ conditions }}</p>
    <!-- D-080: 입력 문장이 반영된 단서(done.applied_note_tags, 최대 5개). 없으면 그리지 않는다. 누르는 곳이 아닌 정적 배지 -->
    <div v-if="state.appliedNoteTags.length" class="note-tags" data-testid="applied-note-tags" role="group" aria-label="입력 내용 반영">
      <span class="note-tags-label">반영됨</span>
      <ul class="note-tag-list"><li v-for="(t, i) in state.appliedNoteTags" :key="`${i}:${t}`" class="note-tag">{{ t }}</li></ul>
    </div>
    <div v-if="state.fallback" class="notice" role="status" data-testid="fallback">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">AI 없이 고른 결과예요</p>
        <p class="notice-detail">AI가 답을 주지 못해 조건과 거리로만 골랐어요. 그래서 한 줄 소개가 짧아요. [다시 추천]으로 다시 받아 볼 수 있어요.</p></div>
    </div>
    <!-- 안내 띠 순서(결과.md 5절): AI 없이 → 꼭 갈 곳 못 찾음 → 꼭 갈 곳 휴무 → 메모 → 완화. 모두 파란 안내 띠 -->
    <div v-if="mvUnmatched" class="notice mv-notice" role="status" data-testid="mv-unmatched">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">{{ mvUnmatched.title }}</p>
        <p v-if="mvUnmatched.items.length === 1 && !mvUnmatched.more" class="notice-detail" data-testid="mv-unmatched-line">{{ mvUnmatched.items[0].text }}<span
          v-if="mvUnmatched.items[0].custom" class="g-src"> Google Maps</span></p>
        <ul v-else class="notice-list"><li v-for="l in mvUnmatched.items" :key="l.text" class="notice-detail" data-testid="mv-unmatched-line">{{ l.text }}<span
          v-if="l.custom" class="g-src"> Google Maps</span></li><li
          v-if="mvUnmatched.more" class="notice-detail" data-testid="mv-unmatched-more">외 {{ mvUnmatched.more }}곳</li></ul>
        <p v-for="d in mvUnmatched.details" :key="d" class="notice-detail">{{ d }}</p>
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
    <!-- P2 완화 안내(단일 루트): 서버가 후보 부족으로 조건을 풀었을 때만. 알림(파란 띠)이라 경고 노랑이 아니고, 초점은 옮기지 않는다 -->
    <div v-if="relaxed && !multi" class="notice" role="status" data-testid="relaxed">
      <p class="notice-head">안내</p>
      <div class="notice-body"><p class="notice-title">{{ relaxed.title }}</p>
        <ul class="notice-list"><li v-for="l in relaxed.lines" :key="l" class="notice-detail">{{ l }}</li></ul>
        <div class="relax"><button type="button" class="relax-btn" data-testid="relaxed-back" @click="$emit('back')">조건 바꾸기</button></div></div>
    </div>
    <p class="sr" role="status" data-testid="replace-status">{{ replaceMsg }}</p>
    <p class="sr" role="status" data-testid="fix-status">{{ fixMsg }}</p>
    <!-- 대중교통 [추정] 구간 보정 배너(결과.md 5-1-4): 평범한 영역(role 없음), 안내 띠 아래·날짜 탭 위. 데스크톱 모양에는 닫기가 없고, 터치·모바일 안내 모양에만 [✕ 안내 닫기] -->
    <div v-if="banner && banner.kind !== 'none'" class="fix-banner-wrap" :class="{ hiding }" data-testid="fix-banner-wrap">
      <div class="fix-banner-clip"><div class="fix-banner" :class="banner.kind" data-testid="fix-banner">
        <p class="fix-banner-text">
          <template v-if="banner.kind === 'done'">{{ fixText.bannerDone(banner.c) }}</template>
          <template v-else>대중교통 <b>{{ banner.n }}</b>구간이 추정값이에요<template v-if="banner.kind === 'touch'"> · {{ fixText.bannerTouch }}</template></template>
        </p>
        <button v-if="banner.kind === 'pending'" type="button" class="fix-banner-btn" data-testid="fix-banner-btn"
                @click="emit('fixOpen', $event.currentTarget as HTMLElement)">{{ fixText.bannerButton }}</button>
        <button v-if="banner.kind === 'touch'" type="button" class="fix-banner-x" aria-label="안내 닫기" data-testid="fix-banner-x" @click="emit('fixDismiss')"><span aria-hidden="true">✕</span></button>
      </div></div>
    </div>

    <!-- P5 여러 날: 날짜 탭 바(맨 앞 [전체], 처음 열림) + 탭 패널. 단일 루트에는 없다 -->
    <template v-if="multi">
      <div class="day-tabs" role="tablist" aria-label="날짜별 루트" data-testid="day-tabs">
        <button v-for="(t, i) in TABS" :id="`tab-${t}`" :key="t" :ref="(el) => { if (el) tabEls[i] = el as HTMLElement; }" type="button" class="day-tab"
                :class="{ on: t === curTab }" role="tab" :aria-selected="t === curTab" aria-controls="day-panel" :tabindex="t === curTab ? 0 : -1"
                :aria-disabled="tabLocked && t !== curTab ? 'true' : undefined" :data-testid="`tab-${t}`"
                :aria-label="t === 'all' ? '전체' : `${t}일차 ${mdOf(t)}`"
                @click="selectTab(t)" @keydown="onTabKey($event, i)">
          <span class="dt-a">{{ t === "all" ? "전체" : `${t}일차` }}</span><span v-if="t !== 'all'" class="dt-b num">{{ mdOf(t) }}</span>
        </button>
      </div>
      <p class="sr" role="status" data-testid="tab-status">{{ tabMsg }}</p>
    </template>
    <!-- 탭 패널(여러 날): [전체] = 요약 카드 목록, 일차 = 그날 요약·안내·시간표. 단일 루트는 역할 없는 묶음 -->
    <div :id="multi ? 'day-panel' : undefined" :role="multi ? 'tabpanel' : undefined" :aria-labelledby="multi ? `tab-${curTab}` : undefined" data-testid="day-panel">
      <template v-if="multi">
        <!-- [전체]: 날짜별 압축 요약 카드(날마다 1개). 누르면 그 일차 탭 -->
        <ul v-if="curTab === 'all'" class="day-cards" data-testid="day-cards">
          <li v-for="d in days" :key="d">
            <button type="button" class="day-card" :data-testid="`day-card-${d}`" :aria-disabled="tabLocked ? 'true' : undefined"
                    :aria-label="`${d}일차 ${mdOf(d)} 상세 보기, ${dayInfo(d).places.length}곳`"
                    :aria-describedby="`dc-flow-${d}${dayInfo(d).relaxed ? ` dc-hint-${d}` : ''}`" @click="openDay(d)">
              <span class="dc-top"><span class="dc-dot" aria-hidden="true" :style="{ background: dayVar(d) }" /><span class="dc-title">{{ dayInfo(d).line }}</span><span class="dc-chev" aria-hidden="true">›</span></span>
              <span :id="`dc-flow-${d}`" class="dc-flow">{{ dayInfo(d).places.map((p, n) => `${circled(n + 1)} ${p.name_ko}`).join(" → ") }}</span>
              <span v-if="dayInfo(d).relaxed" :id="`dc-hint-${d}`" class="dc-hint" data-testid="day-card-hint">{{ RELAXED_CARD_HINT }}</span>
            </button>
          </li>
        </ul>
        <template v-else>
          <h3 ref="daySummary" class="day-sum" tabindex="-1" data-testid="day-summary">{{ dayInfo(curDay!).line }}</h3>
          <div v-if="relaxed" class="notice" data-testid="relaxed">
            <p class="notice-head">안내</p>
            <div class="notice-body"><p class="notice-title">{{ relaxed.title }}</p>
              <ul class="notice-list"><li v-for="l in relaxed.lines" :key="l" class="notice-detail">{{ l }}</li></ul>
              <div class="relax"><button type="button" class="relax-btn" data-testid="relaxed-back" @click="$emit('back')">조건 바꾸기</button></div></div>
          </div>
        </template>
      </template>

    <ol v-if="!multi || curTab !== 'all'" class="tl" data-testid="timeline">
      <template v-for="(r, i) in rows" :key="i">
        <template v-if="r.kind === 'start'">
          <li v-if="startLabel" class="stop" data-testid="start-row">
            <span class="rail" :class="railAfter(i)"><span class="stopno startno">출발</span></span>
            <span class="body"><span class="pname">{{ startLabel }}</span></span>
          </li>
        </template>
        <li v-else-if="r.kind === 'leg'" class="leg" data-testid="leg" data-focus :data-fix-key="keyOf(r.leg)"
            :class="{ est: r.leg.mode === 'transit_est' && !fixedOf(r.leg), fixed: !!fixedOf(r.leg), flash: flash === keyOf(r.leg), selected: sameFocus(focus, { kind: 'leg', to: r.leg.to }) }"
            @click="pick($event, { kind: 'leg', to: r.leg.to })">
          <span class="line" />
          <span class="what">
            <!-- 보정한 구간: 첫 줄 = 대중교통 {M}분 · 환승 {k}회, [추정] 자리에 [보정함], 둘째 줄 = 타는 역 → 내리는 역, [자세히]로 펼침(결과.md 5-1-7) -->
            <button type="button" class="pick" data-testid="pick" :data-fix-pick="keyOf(r.leg)" :data-fix-target="keyOf(r.leg)" :aria-pressed="sameFocus(focus, { kind: 'leg', to: r.leg.to })"
                    @click="emit('focus', { kind: 'leg', to: r.leg.to })">{{ fixedOf(r.leg) ? correctionTitle(fixedOf(r.leg)!) : legText(r.leg) }}<span class="sr"> 구간 지도에서 보기</span></button>
            <span v-if="fixedOf(r.leg)" class="tag t-fixed" data-testid="fixed-badge">보정함</span>
            <span v-else-if="r.leg.estimated" class="tag t-est" data-testid="estimate-badge">추정</span>
            <a v-if="r.leg.maps_url" :href="r.leg.maps_url" target="_blank" rel="noopener" data-testid="leg-link">
              {{ r.leg.mode === "transit_est" ? "대중교통 길찾기" : "길찾기" }}<span class="sr">(새 창)</span></a>
            <button v-if="canFix(r.leg)" type="button" class="act fix-leg-btn" data-testid="fix-leg-btn"
                    @click="emit('fixOpen', $event.currentTarget as HTMLElement, { day: curDay, leg: r.leg })">이 구간 보정하기</button>
            <template v-if="fixedOf(r.leg)">
              <span v-if="fixedOf(r.leg)!.route" class="fix-route-wrap"><span class="fix-route" data-testid="fixed-route">{{ fixedOf(r.leg)!.route }}</span></span>
              <button type="button" class="act" data-testid="fix-detail-btn" :aria-expanded="!!detailOpen[keyOf(r.leg)]" :aria-controls="`fixd-${keyOf(r.leg)}`"
                      :aria-label="`${nameOf(r.leg.from)} → ${nameOf(r.leg.to)} 구간 자세히`"
                      @click="detailOpen[keyOf(r.leg)] = !detailOpen[keyOf(r.leg)]">{{ detailOpen[keyOf(r.leg)] ? "접기" : "자세히" }}</button>
              <div v-if="detailOpen[keyOf(r.leg)]" :id="`fixd-${keyOf(r.leg)}`" class="fix-detail" data-testid="fix-detail">
                <ul>
                  <li v-for="(d, k) in fixedOf(r.leg)!.rows" :key="k"><span class="fd-lab">{{ d.label }}</span> {{ d.value }}</li>
                </ul>
                <p v-if="fixedOf(r.leg)!.fareText">{{ fixedOf(r.leg)!.fareText }}</p>
                <p v-if="fixedOf(r.leg)!.attribution">출처: {{ fixedOf(r.leg)!.attribution }}</p>
              </div>
            </template>
          </span>
        </li>
        <li v-else class="stop" data-testid="place-card" data-focus :data-place="r.place.id"
            :class="{ selected: sameFocus(focus, { kind: 'place', id: r.place.id }), changed: r.place.id === changedId }"
            @click="pick($event, { kind: 'place', id: r.place.id })">
          <span class="rail" :class="railAfter(i)"><span class="stopno">{{ r.index }}</span></span>
          <div class="body">
            <button type="button" class="pname pick" data-testid="pick" :aria-pressed="sameFocus(focus, { kind: 'place', id: r.place.id })"
                    @click="emit('focus', { kind: 'place', id: r.place.id })"><span :lang="isCustomId(r.place.id) ? japaneseLang(r.place.name_ko) : undefined">{{ r.place.name_ko }}</span><small
                    v-if="r.place.name_local" lang="ja">{{ r.place.name_local }}</small><span class="sr"> 지도에서 보기</span></button>
            <!-- D-081: 지도에서 고른 곳은 소개가 일반 문장이고 휴무를 모른다 → 표식(T5)과 구글이 준 이름의 출처 -->
            <p v-if="isCustomId(r.place.id)" class="custom-mark" data-testid="custom-mark">지도에서 고른 곳 <span class="g-src">Google Maps</span></p>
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
              <!-- 지도에서 고른 곳은 우리 DB 장소가 아니라 고칠 대상이 없어 신고를 숨긴다(링크는 한 줄) -->
              <template v-if="!isCustomId(r.place.id)">
              <span class="acts-break" aria-hidden="true" />
              <button type="button" class="act" data-testid="report" :disabled="!state.recId"
                      @click="$emit('report', { id: r.place.id, name_ko: r.place.name_ko })">정보가 틀렸어요</button>
              </template>
            </div>
            <p v-if="replaceError && replaceErrorId === r.place.id" class="status error" role="alert" data-testid="replace-error">{{ replaceError }}</p>
          </div>
        </li>
      </template>
    </ol>
    </div>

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
/* 날짜 탭 바(P5): 8개가 넘치면 바 안에서만 가로 스크롤, 스크롤해도 위에 붙는다. 고른 탭 = 옅은 파랑 + 파랑 아래 선 + 굵은 글 */
.day-tabs { display: flex; overflow-x: auto; position: sticky; top: calc(var(--space-sm) * -1); z-index: 1; margin: 0 0 var(--space-sm); background: var(--color-bg); border-bottom: 1px solid var(--color-line); }
.day-tab { flex: none; min-width: 76px; min-height: 52px; box-sizing: border-box; display: flex; flex-direction: column; align-items: center; justify-content: center;
  padding: 0 var(--space-sm); border: 0; border-bottom: 3px solid transparent; background: var(--color-bg); color: var(--color-ink); cursor: pointer; }
.day-tab:hover { background: var(--color-surface); }
.day-tab.on { background: var(--color-route-soft); color: var(--color-route-ink); border-bottom-color: var(--color-route); font-weight: 700; }
.day-tab[aria-disabled="true"] { color: var(--color-muted); cursor: default; }
.dt-a { font-size: var(--font-size-base); }
.dt-b { font-size: var(--font-size-xs); color: var(--color-muted); font-weight: 400; }
.day-tab.on .dt-b { color: var(--color-route-ink); }
/* [전체] 탭 날짜별 요약 카드 */
.day-cards { list-style: none; margin: var(--space-md) 0; padding: 0; display: grid; gap: var(--space-sm); }
.day-card { width: 100%; min-height: var(--size-touch); box-sizing: border-box; display: flex; flex-direction: column; gap: var(--space-xs); text-align: left;
  padding: var(--space-md); border: 1px solid var(--color-line); border-radius: var(--radius-lg); background: var(--color-bg); cursor: pointer; }
.day-card:hover { background: var(--color-surface); }
.day-card[aria-disabled="true"] { cursor: default; }
.dc-top { display: flex; align-items: center; gap: var(--space-sm); }
.dc-dot { flex: none; width: var(--space-md); height: var(--space-md); border-radius: 50%; }
.dc-title { flex: 1; min-width: 0; font-size: var(--font-size-base); font-weight: 700; overflow-wrap: anywhere; }
.dc-chev { flex: none; color: var(--color-muted); font-size: var(--font-size-xl); line-height: 1; }
.dc-flow { font-size: var(--font-size-md); overflow-wrap: anywhere; }
.dc-hint { font-size: var(--font-size-sm); color: var(--color-muted); }
.day-sum { margin: var(--space-md) 0; font-size: var(--font-size-lg); font-weight: 700; overflow-wrap: anywhere; }
/* 꼭 갈 곳 안내 띠: 긴 장소 이름·검색어도 375에서 넘치지 않게 */
.mv-notice { overflow-wrap: anywhere; }
.g-src { font-size: var(--font-size-xs); color: var(--color-muted); white-space: nowrap; }
.custom-mark { margin: var(--space-xxs) 0 0; font-size: var(--font-size-sm); color: var(--color-muted); }
/* 대중교통 보정 배너(결과.md 5-1-4): 바탕 bg·테두리 line·왼쪽 막대 est(추정 이야기)·글자 ink. 완료/닫기 때 높이가 0으로 접힌다(M9 motion.settle, reduced-motion은 전역 규칙이 전환을 끔) */
.fix-banner-wrap { display: grid; grid-template-rows: 1fr; transition: grid-template-rows var(--motion-settle) var(--motion-fly-easing); margin: 0 0 var(--space-md); }
.fix-banner-wrap.hiding { grid-template-rows: 0fr; margin-bottom: 0; }
.fix-banner-clip { min-height: 0; overflow: hidden; }
.fix-banner { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--space-sm); box-sizing: border-box; padding: 0 var(--space-xs) 0 var(--space-md); border: 1px solid var(--color-line); border-left: var(--space-xs) solid var(--color-est); background: var(--color-bg); color: var(--color-ink); }
.fix-banner-text { flex: 1 1 14em; margin: 0; padding: var(--space-xs) 0; font-size: var(--font-size-md); overflow-wrap: anywhere; }
.fix-banner-btn { min-height: var(--size-touch); padding: 0 var(--space-sm); border: 0; background: none; color: var(--color-route); font: inherit; font-size: var(--font-size-md); font-weight: 700; cursor: pointer; }
.fix-banner-btn:hover { background: var(--color-surface); }
.fix-banner-x { flex: none; width: var(--size-touch); height: var(--size-touch); border: 0; background: none; color: var(--color-muted); font-size: var(--font-size-lg); cursor: pointer; }
.fix-banner-x:hover { color: var(--color-ink); }
/* 확정한 구간 줄: [보정함] 태그·둘째 줄·[자세히]·펼침(5-1-7). 바뀐 줄은 옅은 파랑으로 켜졌다 꺼진다(M8) */
.t-fixed { display: inline-block; font-size: var(--font-size-xs); font-weight: 700; padding: 0 var(--space-sm); border-radius: var(--radius-sm); line-height: 1.6; background: var(--color-route-soft); color: var(--color-route-ink); }
.fix-route-wrap { flex-basis: 100%; display: grid; grid-template-rows: 1fr; }
.fix-route { min-height: 0; overflow: hidden; font-size: var(--font-size-sm); color: var(--color-muted); }
.fix-detail { flex-basis: 100%; font-size: var(--font-size-sm); color: var(--color-ink); }
.fix-detail ul { margin: 0; padding: 0; list-style: none; }
.fix-detail p { margin: var(--space-xxs) 0 0; color: var(--color-muted); }
.fd-lab { display: inline-block; min-width: 4.5em; color: var(--color-muted); }
.leg.flash .what { animation: fix-flash var(--motion-settle) ease-out both; }
.leg.flash .fix-route-wrap { animation: fix-grow var(--motion-settle) var(--motion-fly-easing) both; } /* M8: 한 줄 → 접힌 두 줄로 바뀔 때 높이가 자란다(움직임 줄이기는 전역 규칙이 끈다) */
.leg.flash .pick { animation: fix-fade var(--motion-settle) ease-out both; }
@keyframes fix-flash { from { background: var(--color-route-soft); } to { background: transparent; } }
@keyframes fix-grow { from { grid-template-rows: 0fr; } to { grid-template-rows: 1fr; } }
@keyframes fix-fade { from { opacity: 0; } to { opacity: 1; } }
.mv-notice .notice-detail + .notice-detail, .mv-notice .notice-list + .notice-detail { margin-top: var(--space-xs); }
</style>
