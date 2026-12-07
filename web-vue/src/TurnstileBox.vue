<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { renderTurnstile, type TurnstileWidget } from "@ai-travel/core";

const props = defineProps<{ siteKey: string }>();
const token = defineModel<string | null>({ required: true });
const el = ref<HTMLElement>();
const loadError = ref("");
let widget: TurnstileWidget | undefined;

onMounted(async () => {
  try {
    widget = await renderTurnstile(el.value!, props.siteKey, (t) => { token.value = t; });
  } catch (e) {
    loadError.value = (e as Error).message;
  }
});
// 토큰은 한 번만 쓸 수 있다: 조건 화면을 떠나면 위젯을 지우고, 돌아오면 새로 그려 새 토큰을 받는다
onBeforeUnmount(() => { widget?.remove(); token.value = null; });
</script>

<template>
  <div class="turnstile" data-testid="turnstile">
    <div ref="el" />
    <p v-if="loadError" class="status error">{{ loadError }}</p>
  </div>
</template>
