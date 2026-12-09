<script setup lang="ts">
/** /privacy·/terms 화면(L5). 모양은 /attributions와 같게(맨 위 돌아가기), 문구는 core/src/legal/*.md 그대로. */
import { h, type FunctionalComponent } from "vue";
import { LEGAL_DOCS, type Block, type Inline, type LegalPath } from "@ai-travel/core";

const props = defineProps<{ path: LegalPath; inDialog?: boolean }>(); // inDialog: 바닥 링크 팝업 안(돌아가기 링크 없음)
const blocks = LEGAL_DOCS[props.path];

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
    const b: Block = blocks[k];
    if (b.t === "h1" || b.t === "h2") return `${text(b.inl)} 표`;
  }
  return "문서 표";
}
</script>

<template>
  <section class="attributions legal" data-testid="legal">
    <a v-if="!inDialog" href="/" class="back" data-testid="home">← 루트로 돌아가기</a>
    <template v-for="(b, i) in blocks" :key="i">
      <h2 v-if="b.t === 'h1'"><Inl :inl="b.inl" /></h2>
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
  </section>
</template>
