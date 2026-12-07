<script setup lang="ts">
import { computed } from "vue";
import { errorNotice, relaxSuggestions, type ErrorCode, type RelaxForm, type RelaxSuggestion } from "@ai-travel/core";

/** 오류·거절 안내(S5): 한도 초과(429 종류별)·사람 확인 실패(403)·후보 부족(조건 완화 제안)·다시 시도. */
const props = defineProps<{ code: ErrorCode; hint: string; form: RelaxForm }>();
defineEmits<{ relax: [patch: RelaxSuggestion["patch"]] }>();

const notice = computed(() => errorNotice(props.code, props.hint));
const suggestions = computed(() => (notice.value.kind === "relax" ? relaxSuggestions(props.form) : []));
</script>

<template>
  <div class="notice" :class="notice.kind" data-testid="notice" :data-kind="notice.kind">
    <p class="notice-title">{{ notice.title }}</p>
    <p v-if="notice.detail" class="notice-detail">{{ notice.detail }}</p>
    <div v-if="suggestions.length" class="relax">
      <button v-for="s in suggestions" :key="s.label" type="button" class="chip" data-testid="relax"
              @click="$emit('relax', s.patch)">{{ s.label }}</button>
    </div>
  </div>
</template>
