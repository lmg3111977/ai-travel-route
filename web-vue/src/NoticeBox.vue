<script setup lang="ts">
import { computed } from "vue";
import { noticeFor, type CapKind, type ErrorCode, type RelaxForm, type RelaxSuggestion } from "@ai-travel/core";

/** 오류·거절 안내(S5): 한도 초과(429 종류별)·사람 확인 실패(403)·후보 부족(조건 완화 제안)·다시 시도.
 * 모양(시안 v2 2·3번): 안내는 파란 띠, 한도·확인 실패는 노란 띠(GOV.UK 알림), 다시 시도·입력 문제는 빨간 오류 요약. */
const props = defineProps<{ code: ErrorCode; hint: string; cap?: CapKind | null; form: RelaxForm }>();
defineEmits<{ relax: [patch: RelaxSuggestion["patch"]]; example: [] }>();

const view = computed(() => noticeFor({ code: props.code, hint: props.hint, cap: props.cap }, props.form));
const notice = computed(() => view.value.notice);
const suggestions = computed(() => view.value.suggestions);
const HEAD = { relax: "안내", limit: "한도", bot: "확인 실패" } as const;
const head = computed(() => (notice.value.kind in HEAD ? HEAD[notice.value.kind as keyof typeof HEAD] : ""));
</script>

<template>
  <div :class="head ? ['notice', { warn: notice.kind !== 'relax' }] : 'errsum'" role="alert" data-testid="notice" :data-kind="notice.kind">
    <p v-if="head" class="notice-head">{{ head }}</p>
    <div :class="{ 'notice-body': head }">
      <p class="notice-title">{{ notice.title }}</p>
      <p v-if="notice.detail" class="notice-detail">{{ notice.detail }}</p>
      <div v-if="suggestions.length" class="relax">
        <button v-for="s in suggestions" :key="s.label" type="button" class="relax-btn" data-testid="relax"
                @click="$emit('relax', s.patch)">{{ s.label }} <b>조건에 넣기</b></button>
      </div>
      <!-- 한도 3종: 기다리는 동안 볼 수 있게 [예시 루트 보기](D-059 ⑤) -->
      <p v-if="notice.kind === 'limit'" class="notice-detail">
        <button type="button" class="linklike tall" data-testid="limit-example" @click="$emit('example')">예시 루트 보기</button></p>
    </div>
  </div>
</template>
