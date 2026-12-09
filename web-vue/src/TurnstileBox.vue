<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { renderTurnstile, type TurnstileWidget } from "@ai-travel/core";

// hidden(D-054 ⑯, 메인 화면): 평소 숨기고 run()을 부를 때 검사한다. 사람 확인이 필요할 때만 위젯이 이 자리(주 버튼 위)에 보인다.
// hidden이 아니면(결과·멈춤 화면의 [다시 추천]·[다시 시도]용) 예전처럼 늘 보이고 바로 검사한다(D-048 ⑯).
const props = defineProps<{ siteKey: string; hidden?: boolean }>();
const token = defineModel<string | null>({ required: true });
const el = ref<HTMLElement>();
const loadError = ref("");
let widget: TurnstileWidget | undefined;
let pending: ((t: string | null) => void) | undefined;
let mounted: Promise<void> | undefined;

function onToken(t: string | null) {
  token.value = t;
  pending?.(t);
  pending = undefined;
}

function mount() {
  mounted = renderTurnstile(el.value!, props.siteKey, onToken, undefined, { hidden: props.hidden })
    .then((w) => { widget = w; loadError.value = ""; })
    .catch((e) => { loadError.value = (e as Error).message; });
}
onMounted(mount);
// 토큰은 한 번만 쓸 수 있다: 화면을 떠나면 위젯을 지우고, 돌아오면 새로 그려 새 토큰을 받는다
onBeforeUnmount(() => { widget?.remove(); token.value = null; pending?.(null); pending = undefined; });

/** 숨은 검사를 실행하고 토큰(실패·만료·시간 초과면 null)을 기다린다. 처음 그리기가 실패했으면 한 번 다시 그린다. */
async function run(): Promise<string | null> {
  await mounted;
  if (!widget) { mount(); await mounted; }
  if (!widget) return null;
  return new Promise((resolve, reject) => {
    pending = resolve;
    try { widget!.execute(); } catch (e) { pending = undefined; reject(e); }
  });
}
defineExpose({ run });
</script>

<template>
  <div class="turnstile" :class="{ hidden }" data-testid="turnstile">
    <div ref="el" />
    <p v-if="loadError" class="status error">{{ loadError }}</p>
  </div>
</template>
