<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { REVEAL_INTERVAL_MS, STAGES, createReveal, stageLabel, type CapKind, type ErrorCode, type RelaxForm, type RelaxSuggestion, type RouteState } from "@ai-travel/core";
import NoticeBox from "./NoticeBox.vue";

const props = defineProps<{
  state: RouteState; connError: { title: string; detail: string } | null; refusal: { code: ErrorCode; hint: string; cap?: CapKind | null } | null; form: RelaxForm;
  excluded: number; againDisabled: boolean; halted: boolean;
}>();
defineEmits<{ back: []; relax: [patch: RelaxSuggestion["patch"]]; resetAgain: []; retry: []; example: [] }>();

const THEME_KO = { sight: "관광지", food: "맛집", cafe: "카페" } as const;
const BADGE_KO = { community_pick: "일관갤 추천", lesser_known: "덜 알려진 곳" } as const;
// 옛 백엔드(P1c 전)는 reason "time"도 보낸다(프론트 먼저 배포) — 모르는 사유는 "루트에서 뺐어요"
const REMOVED_KO = { closed: "영업하지 않아 뺐어요" } as const;

const current = computed(() => (props.state.stage ? STAGES.indexOf(props.state.stage) : -1));
const finished = computed(() => props.state.phase !== "waiting" || !!props.connError || !!props.refusal);
const problem = computed(() => props.refusal ?? props.state.error);
const waiting = computed(() => props.state.phase === "waiting" && !props.connError && !props.refusal);
// D-075: 서버가 장소를 한꺼번에 보내도 목록에는 시간 차를 두고 하나씩 띄운다(설계/디자인/모션.md M1).
// 끝났거나(결과·오류·끊김) 움직임 줄이기 설정이면 남은 장소를 바로 모두 보인다(실제 결과를 연출로 늦추지 않음).
const reduceMotion = !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const shown = ref(0);
const reveal = createReveal((n) => (shown.value = n), reduceMotion ? 0 : REVEAL_INTERVAL_MS);
watch(() => [props.state.places.length, finished.value] as const, ([n, done]) => reveal.update(n, done), { immediate: true });
onBeforeUnmount(() => reveal.stop());
const visible = computed(() => props.state.places.slice(0, shown.value));
// 스트림이 시작되기 전(단계·장소를 하나도 받지 못함)에 멈추면 '멈췄어요'가 아니라 '만들지 못했어요'(명세 대기.md 4절, 감사 A19)
const started = computed(() => !!props.state.stage || props.state.places.length > 0);
const title = computed(() => (waiting.value ? "루트를 만드는 중" : props.halted && started.value ? "루트를 만들다 멈췄어요" : "루트를 만들지 못했어요"));
// 감사 A7: 누른 [루트 만들기]·[다시 추천]이 사라지므로 초점을 이 화면 제목으로(키보드·화면 읽기가 처음부터 다시 시작하지 않게)
const head = ref<HTMLElement>();
onMounted(() => head.value?.focus());
const STEP_SR = { done: "완료", now: "진행 중", halt: "멈춤", "": "대기" } as const;
/** 상태 줄(W1): 단계와 도착 수를 짧게. 시작 전이면 시작 중. */
const statusLine = computed(() => {
  if (!props.state.stage) return "루트 만들기를 시작하는 중…";
  const n = visible.value.length;
  return `${stageLabel(props.state.stage)}…${n ? ` ${n}곳 도착` : ""}`;
});
function stepClass(i: number): keyof typeof STEP_SR {
  if (i < current.value || props.state.phase === "done") return "done";
  if (i !== current.value) return "";
  return waiting.value ? "now" : props.halted ? "halt" : "";
}
</script>

<template>
  <section class="waiting">
    <h2 ref="head" class="route-head" tabindex="-1">{{ title }}</h2>
    <ol v-if="!refusal && (waiting || started)" class="steps" aria-label="진행 단계" data-testid="stages">
      <li v-for="(s, i) in STAGES" :key="s" class="step" :class="stepClass(i)"><span class="dot" aria-hidden="true" />
        <span>{{ stageLabel(s) }}<span class="sr"> ({{ STEP_SR[stepClass(i)] }})</span></span></li>
    </ol>

    <div v-if="connError" class="errsum" role="alert" data-testid="status">
      <p class="notice-title">{{ connError.title }}</p>
      <p class="notice-detail">{{ connError.detail }}</p>
    </div>
    <NoticeBox v-else-if="problem" :code="problem.code" :hint="problem.hint" :cap="problem.cap" :form="form"
               @relax="$emit('relax', $event)" @example="$emit('example')" />
    <p v-else class="status" role="status" data-testid="status">{{ statusLine }}</p>

    <ol class="arr" aria-label="도착한 장소" data-testid="places">
      <li v-for="(p, i) in visible" :key="p.id">
        <span class="stopno">{{ i + 1 }}</span>
        <div class="grow">
          <div class="pname">{{ p.name_ko }}<small v-if="p.name_local" lang="ja">{{ p.name_local }}</small></div>
          <div class="tags">
            <span class="tag" :class="`t-${p.theme}`">{{ THEME_KO[p.theme] }}</span>
            <span v-for="b in p.badges" :key="b" class="tag t-note">{{ BADGE_KO[b] }}</span>
            <span v-if="p.closed_unknown" class="tag t-warn">휴무일 미확인</span>
          </div>
          <div v-if="p.price_band === null" class="meta">가격 미확인</div>
          <p v-if="state.intros[p.id]" class="intro">{{ state.intros[p.id].text }}</p>
          <a v-if="state.intros[p.id]?.attribution" class="src" :href="state.intros[p.id].attribution!.url" target="_blank" rel="noopener">
            출처 위키보이지({{ state.intros[p.id].attribution!.license }}, 변경함)<span class="sr">(새 창)</span></a>
        </div>
      </li>
      <li v-if="waiting" class="wait" aria-hidden="true">
        <span class="stopno">{{ visible.length + 1 }}</span>
        <span class="grow"><span class="sk" style="width: 55%" /><span class="sk" style="width: 35%" /></span>
      </li>
    </ol>
    <ul v-if="state.removed.length" class="removed">
      <li v-for="r in state.removed" :key="r.id">{{ r.name_ko }} — {{ REMOVED_KO[r.reason] ?? "루트에서 뺐어요" }}</li>
    </ul>

    <slot name="check" />
    <div v-if="finished" class="btns">
      <button v-if="halted" type="button" class="btn1" data-testid="retry" :disabled="againDisabled" @click="$emit('retry')">다시 시도</button>
      <button v-if="problem?.code === 'NOT_ENOUGH_CANDIDATES' && excluded" type="button" class="btn1" data-testid="reset-again"
              :disabled="againDisabled" @click="$emit('resetAgain')">본 장소도 다시 넣고 다시 추천</button>
      <button type="button" class="btn2" data-testid="back" @click="$emit('back')">조건 바꾸기</button>
    </div>
  </section>
</template>
