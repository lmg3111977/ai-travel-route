<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { renderTurnstile, type TurnstileWidget } from "@ai-travel/core";

// 사람 확인(D-054 ⑯, D-064 ⑤로 결과·대기 화면까지): 평소 숨기고 run()을 부를 때 검사한다.
// 사람 확인이 필요할 때만 위젯이 이 자리(주 버튼 바로 위)에 보인다. 실패하면 같은 자리에 안내(failed, action = 다시 누를 버튼 이름 + 조사, 예: "[다시 추천]을").
const props = defineProps<{ siteKey: string; failed?: boolean; action: string }>();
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
  mounted = renderTurnstile(el.value!, props.siteKey, onToken, undefined, { hidden: true })
    .then((w) => { widget = w; loadError.value = ""; })
    .catch((e) => { loadError.value = (e as Error).message; });
}
// 확인 창은 Cloudflare가 닫힌 shadow DOM 안에 그려 CSS로는 보이는지 알 수 없다: 높이가 생길 때만 자리를 띄운다(shown)
const shown = ref(false);
let sizeWatch: ResizeObserver | undefined;
onMounted(() => {
  mount();
  if (typeof ResizeObserver === "function") {
    sizeWatch = new ResizeObserver(([e]) => { shown.value = e.contentRect.height > 0; });
    sizeWatch.observe(el.value!);
  }
});
// 토큰은 한 번만 쓸 수 있다: 화면을 떠나면 위젯을 지우고, 돌아오면 새로 그려 새 토큰을 받는다
onBeforeUnmount(() => { sizeWatch?.disconnect(); widget?.remove(); token.value = null; pending?.(null); pending = undefined; });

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
  <div class="turnstile" data-testid="turnstile">
    <div v-if="failed" class="notice warn" role="alert" data-testid="bot-fail">
      <p class="notice-head">확인 실패</p>
      <div class="notice-body">
        <p class="notice-title">사람인지 확인하지 못했어요</p>
        <p class="notice-detail">잠시 뒤 {{ action }} 다시 눌러 주세요. 확인 상자가 보이면 체크해 주세요.</p>
      </div>
    </div>
    <div ref="el" class="ts-widget" :class="{ shown }" />
    <p v-if="loadError" class="status error">{{ loadError }}</p>
  </div>
</template>
