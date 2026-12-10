<script setup lang="ts">
/** /privacy·/terms 화면(L5). 모양은 /attributions와 같게(맨 위 돌아가기), 문구는 core/src/legal/*.md 그대로.
 * 개정 고지(2026-12-10): 시행일 전에는 지금 유효한 이전판이 본문이고 맨 위 안내 상자에서 새 판을 볼 수 있다. 시행일부터는 새 판이 본문이고 맨 아래에서 이전판을 볼 수 있다. */
import { computed, h, nextTick, ref, type FunctionalComponent } from "vue";
import {
  LEGAL_CHANGES, LEGAL_DOCS, LEGAL_EFFECTIVE_DATE, LEGAL_PREV_DATE, LEGAL_PREV_DOCS, defaultLegalVersion, legalPhase, longDate, monthDay,
  type Block, type Inline, type LegalPath,
} from "@ai-travel/core";

const props = defineProps<{ path: LegalPath; inDialog?: boolean; now?: Date }>(); // inDialog: 바닥 링크 팝업 안(돌아가기 링크 없음). now: 시험용 현재 시각
const now = props.now ?? new Date();
const phase = legalPhase(now);
const version = ref<"prev" | "new">(defaultLegalVersion(now));
const blocks = computed(() => (version.value === "new" ? LEGAL_DOCS : LEGAL_PREV_DOCS)[props.path]);
const noun = props.path === "/terms" ? "약관" : "방침";
const effMd = monthDay(LEGAL_EFFECTIVE_DATE);
const prevLong = longDate(LEGAL_PREV_DATE);
const changes = LEGAL_CHANGES[props.path];
const root = ref<HTMLElement>();
/** 판을 바꾸면 초점을 본문 제목으로(눌렀던 버튼이 사라지므로). */
async function switchTo(v: "prev" | "new") {
  version.value = v;
  await nextTick();
  root.value?.querySelector<HTMLElement>("h2")?.focus();
}

const Inl: FunctionalComponent<{ inl: Inline[] }> = (p) => p.inl.map((x) => {
  if (x.t === "b") return h("strong", x.v);
  // 외부 링크는 새 창 + 화면 읽기용 "(새 창)"(감사 A23)
  if (x.t === "a") return x.href.startsWith("http")
    ? h("a", { href: x.href, target: "_blank", rel: "noopener" }, [x.v, h("span", { class: "sr" }, "(새 창)")])
    : h("a", { href: x.href }, x.v);
  return x.v;
});
/** 표 칸 이름 = 바로 앞 제목 + " 표"(감사 A30: 좁은 화면에서 가로로 넘치는 표 칸을 키보드로 밀 수 있게 초점·이름을 줌). */
const text = (inl: Inline[]) => inl.map((x) => x.v).join("");
function tableLabel(i: number) {
  for (let k = i - 1; k >= 0; k--) {
    const b: Block = blocks.value[k];
    if (b.t === "h1" || b.t === "h2") return `${text(b.inl)} 표`;
  }
  return "문서 표";
}
</script>

<template>
  <section ref="root" class="attributions legal" data-testid="legal">
    <a v-if="!inDialog" href="/" class="back" data-testid="home">← 루트로 돌아가기</a>
    <!-- 개정 안내 상자: 알림(role=alert)이 아니라 평범한 영역. 시행일 전엔 두 판 모두에, 시행일부터는 이전판을 볼 때만 -->
    <div v-if="phase === 'notice' || version === 'prev'" class="legal-note" role="note" :aria-label="`${noun} 개정 안내`" data-testid="legal-note">
      <template v-if="phase === 'notice'">
        <p class="legal-note-title">{{ version === "prev" ? `${effMd}부터 바뀝니다` : `${effMd}부터 적용되는 바뀐 ${noun}입니다` }}</p>
        <p class="legal-note-sub">바뀌는 내용</p>
        <ul><li v-for="c in changes" :key="c">{{ c }}</li></ul>
      </template>
      <template v-else>
        <p class="legal-note-title">이전 {{ noun }}({{ prevLong }}판)입니다</p>
        <p class="legal-note-sub">지금은 {{ longDate(LEGAL_EFFECTIVE_DATE) }}판이 적용돼요.</p>
      </template>
      <button v-if="version === 'prev' && phase === 'notice'" type="button" class="legal-switch" data-testid="legal-to-new" @click="switchTo('new')">바뀐 {{ noun }} 보기</button>
      <button v-else type="button" class="legal-switch" data-testid="legal-to-current" @click="switchTo(phase === 'notice' ? 'prev' : 'new')">지금 {{ noun }} 보기</button>
    </div>
    <template v-for="(b, i) in blocks" :key="`${version}-${i}`">
      <h2 v-if="b.t === 'h1'" tabindex="-1"><Inl :inl="b.inl" /></h2>
      <h3 v-else-if="b.t === 'h2'"><Inl :inl="b.inl" /></h3>
      <p v-else-if="b.t === 'p'"><Inl :inl="b.inl" /></p>
      <ul v-else-if="b.t === 'ul'"><li v-for="(it, j) in b.items" :key="j"><Inl :inl="it" /></li></ul>
      <div v-else-if="b.t === 'table'" class="table-wrap" tabindex="0" role="region" :aria-label="tableLabel(i)">
        <table>
          <thead><tr><th v-for="(c, j) in b.head" :key="j"><Inl :inl="c" /></th></tr></thead>
          <tbody><tr v-for="(r, j) in b.rows" :key="j"><td v-for="(c, k) in r" :key="k"><Inl :inl="c" /></td></tr></tbody>
        </table>
      </div>
    </template>
    <p v-if="phase === 'effective' && version === 'new'" class="legal-prev">
      <button type="button" class="legal-switch" data-testid="legal-to-prev" @click="switchTo('prev')">이전 {{ noun }}({{ prevLong }}판) 보기</button></p>
  </section>
</template>

<style scoped>
.legal-note { background: var(--color-route-soft); color: var(--color-ink); border-left: var(--size-line) solid var(--color-route); border-radius: var(--radius-sm); padding: var(--space-md); margin: var(--space-sm) 0 var(--space-lg); }
.legal-note p { margin: 0; }
.legal-note-title { font-weight: 700; font-size: var(--font-size-lg); }
.legal-note-sub { margin-top: var(--space-xs) !important; }
.legal-note ul { margin: var(--space-xs) 0 var(--space-sm); }
.legal-switch { display: inline-flex; align-items: center; min-height: var(--size-touch); padding: 0 var(--space-lg); border: 1px solid var(--color-route); border-radius: var(--radius-md); background: var(--color-bg); color: var(--color-route-ink); font: inherit; font-size: var(--font-size-md); cursor: pointer; text-align: left; }
.legal-switch:hover { background: var(--color-route-soft); }
.legal-prev { margin: var(--space-xl) 0 0; }
</style>
