<script setup lang="ts">
import { computed } from "vue";
import { STAGES, stageLabel, type CapKind, type ErrorCode, type RelaxForm, type RelaxSuggestion, type RouteState } from "@ai-travel/core";
import NoticeBox from "./NoticeBox.vue";

const props = defineProps<{
  state: RouteState; connError: string; refusal: { code: ErrorCode; hint: string; cap?: CapKind | null } | null; form: RelaxForm;
  excluded: number; againDisabled: boolean; halted: boolean;
}>();
defineEmits<{ back: []; relax: [patch: RelaxSuggestion["patch"]]; resetAgain: []; retry: [] }>();

const THEME_KO = { sight: "관광지", food: "맛집", cafe: "카페" } as const;
const BADGE_KO = { community_pick: "일관갤 추천", lesser_known: "덜 알려진 곳" } as const;
const REMOVED_KO = { closed: "영업하지 않아 뺐어요", time: "시간이 모자라 뺐어요" } as const;

const current = computed(() => (props.state.stage ? STAGES.indexOf(props.state.stage) : -1));
const timeOf = computed(() => Object.fromEntries(props.state.timeline.map((t) => [t.id, t])));
const finished = computed(() => props.state.phase !== "waiting" || !!props.connError || !!props.refusal);
const problem = computed(() => props.refusal ?? props.state.error);
const waiting = computed(() => props.state.phase === "waiting" && !props.connError && !props.refusal);
const title = computed(() => (waiting.value ? "루트를 만드는 중" : props.halted ? "루트를 만들다 멈췄어요" : "루트를 만들지 못했어요"));
function stepClass(i: number) {
  if (i < current.value || props.state.phase === "done") return "done";
  if (i !== current.value) return "";
  return waiting.value ? "now" : props.halted ? "halt" : "";
}
</script>

<template>
  <section class="waiting">
    <h2 class="route-head">{{ title }}</h2>
    <ol v-if="!refusal" class="steps" data-testid="stages">
      <li v-for="(s, i) in STAGES" :key="s" class="step" :class="stepClass(i)"><span class="dot" />{{ stageLabel(s) }}</li>
    </ol>

    <div v-if="connError" class="errsum" role="alert" data-testid="status">
      <p class="notice-title">{{ connError }}</p>
      <p class="notice-detail">인터넷 연결을 확인한 뒤 다시 시도해 주세요.</p>
    </div>
    <NoticeBox v-else-if="problem" :code="problem.code" :hint="problem.hint" :cap="problem.cap" :form="form" @relax="$emit('relax', $event)" />
    <p v-else class="status" role="status" data-testid="status">
      {{ state.stage ? stageLabel(state.stage) + "…" : "요청 보내는 중…" }}
    </p>

    <ol class="arr" data-testid="places">
      <li v-for="(p, i) in state.places" :key="p.id">
        <span class="badge">{{ i + 1 }}</span>
        <div class="grow">
          <div class="pname">{{ p.name_ko }}<small>{{ p.name_local }}</small></div>
          <div class="tags">
            <span class="tag" :class="`t-${p.theme}`">{{ THEME_KO[p.theme] }}</span>
            <span v-for="b in p.badges" :key="b" class="tag t-note">{{ BADGE_KO[b] }}</span>
            <span v-if="p.closed_unknown" class="tag t-warn">휴무일 미확인</span>
          </div>
          <div class="meta"><span v-if="timeOf[p.id]" class="num">{{ timeOf[p.id].arrive }} 도착 · </span>{{ p.stay_min }}분<span
            v-if="p.price_band === null"> · 가격 미확인</span></div>
          <p v-if="state.intros[p.id]" class="intro">{{ state.intros[p.id].text }}</p>
          <a v-if="state.intros[p.id]?.attribution" class="src" :href="state.intros[p.id].attribution!.url" target="_blank" rel="noopener">
            출처 위키보이지({{ state.intros[p.id].attribution!.license }}, 변경함)</a>
        </div>
      </li>
      <li v-if="waiting || halted" class="wait" aria-hidden="true">
        <span class="badge">{{ state.places.length + 1 }}</span>
        <span class="grow"><span class="sk" style="width: 55%" /></span>
      </li>
    </ol>
    <ul v-if="state.removed.length" class="removed">
      <li v-for="r in state.removed" :key="r.id">{{ r.name_ko }} — {{ REMOVED_KO[r.reason] }}</li>
    </ul>

    <div v-if="finished" class="btns block">
      <button v-if="halted" type="button" class="btn1" data-testid="retry" :disabled="againDisabled" @click="$emit('retry')">다시 시도</button>
      <button v-if="problem?.code === 'NOT_ENOUGH_CANDIDATES' && excluded" type="button" class="btn1" data-testid="reset-again"
              :disabled="againDisabled" @click="$emit('resetAgain')">본 장소 초기화하고 다시 추천</button>
      <button type="button" class="btn2" data-testid="back" @click="$emit('back')">조건 바꾸기</button>
    </div>
  </section>
</template>
