<script setup lang="ts">
import { computed } from "vue";
import { STAGES, stageLabel, type CapKind, type ErrorCode, type RelaxForm, type RelaxSuggestion, type RouteState } from "@ai-travel/core";
import NoticeBox from "./NoticeBox.vue";

const props = defineProps<{
  state: RouteState; connError: string; refusal: { code: ErrorCode; hint: string; cap?: CapKind | null } | null; form: RelaxForm;
  excluded: number; againDisabled: boolean;
}>();
defineEmits<{ back: []; relax: [patch: RelaxSuggestion["patch"]]; resetAgain: [] }>();

const THEME_KO = { sight: "관광지", food: "맛집", cafe: "카페" } as const;
const BADGE_KO = { community_pick: "일관갤 추천", lesser_known: "덜 알려진 곳" } as const;
const REMOVED_KO = { closed: "영업하지 않아 뺐어요", time: "시간이 모자라 뺐어요" } as const;

const current = computed(() => (props.state.stage ? STAGES.indexOf(props.state.stage) : -1));
const timeOf = computed(() => Object.fromEntries(props.state.timeline.map((t) => [t.id, t])));
const finished = computed(() => props.state.phase !== "waiting" || !!props.connError || !!props.refusal);
const problem = computed(() => props.refusal ?? props.state.error);
</script>

<template>
  <section class="waiting">
    <ol class="stages" data-testid="stages">
      <li v-for="(s, i) in STAGES" :key="s"
          :class="{ done: i < current || state.phase === 'done', now: i === current && state.phase === 'waiting' }">
        {{ stageLabel(s) }}
      </li>
    </ol>

    <NoticeBox v-if="problem" :code="problem.code" :hint="problem.hint" :cap="problem.cap" :form="form" @relax="$emit('relax', $event)" />
    <button v-if="problem?.code === 'NOT_ENOUGH_CANDIDATES' && excluded" type="button" class="primary" data-testid="reset-again"
            :disabled="againDisabled" @click="$emit('resetAgain')">본 장소 초기화하고 다시 추천</button>
    <p v-else-if="state.phase === 'waiting' && !connError" class="status" data-testid="status">
      {{ state.stage ? stageLabel(state.stage) + "…" : "요청 보내는 중…" }}
    </p>
    <p v-else-if="state.phase === 'done'" class="status" data-testid="status">
      완료 ({{ state.places.length }}곳)<span v-if="state.fallback"> · AI 없이 고른 결과예요</span>
    </p>
    <p v-else-if="connError" class="status error" data-testid="status">{{ connError }}</p>

    <ol class="places" data-testid="places">
      <li v-for="p in state.places" :key="p.id">
        <div class="name">
          <span v-if="timeOf[p.id]" class="time">{{ timeOf[p.id].arrive }}</span>
          {{ p.name_ko }} <small>{{ p.name_local }}</small>
        </div>
        <div class="meta">
          {{ THEME_KO[p.theme] }} · {{ p.stay_min }}분
          <span v-if="p.price_band === null"> · 가격 미확인</span>
          <span v-if="p.closed_unknown"> · 휴무일 미확인</span>
          <span v-for="b in p.badges" :key="b" class="badge">{{ BADGE_KO[b] }}</span>
        </div>
        <p v-if="state.intros[p.id]" class="intro">
          {{ state.intros[p.id].text }}
          <a v-if="state.intros[p.id].attribution" :href="state.intros[p.id].attribution!.url" target="_blank" rel="noopener">
            위키보이지({{ state.intros[p.id].attribution!.license }}, 변경함)</a>
        </p>
      </li>
    </ol>
    <ul v-if="state.removed.length" class="removed">
      <li v-for="r in state.removed" :key="r.id"><s>{{ r.name_ko }}</s> — {{ REMOVED_KO[r.reason] }}</li>
    </ul>
    <button v-if="finished" type="button" data-testid="back" @click="$emit('back')">조건 바꾸기</button>
  </section>
</template>
