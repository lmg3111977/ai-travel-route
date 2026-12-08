<script setup lang="ts">
/** /privacy·/terms 화면(L5). 모양은 /attributions와 같게(맨 위 돌아가기), 문구는 core/src/legal/*.md 그대로. */
import { h, type FunctionalComponent } from "vue";
import { LEGAL_DOCS, type Inline, type LegalPath } from "@ai-travel/core";

const props = defineProps<{ path: LegalPath }>();
const blocks = LEGAL_DOCS[props.path];

const Inl: FunctionalComponent<{ inl: Inline[] }> = (p) => p.inl.map((x) => {
  if (x.t === "b") return h("strong", x.v);
  if (x.t === "a") return h("a", x.href.startsWith("http") ? { href: x.href, target: "_blank", rel: "noopener" } : { href: x.href }, x.v);
  return x.v;
});
</script>

<template>
  <section class="attributions legal" data-testid="legal">
    <a href="/" class="back" data-testid="home">← 루트로 돌아가기</a>
    <template v-for="(b, i) in blocks" :key="i">
      <h2 v-if="b.t === 'h1'"><Inl :inl="b.inl" /></h2>
      <h3 v-else-if="b.t === 'h2'"><Inl :inl="b.inl" /></h3>
      <p v-else-if="b.t === 'p'"><Inl :inl="b.inl" /></p>
      <ul v-else-if="b.t === 'ul'"><li v-for="(it, j) in b.items" :key="j"><Inl :inl="it" /></li></ul>
      <div v-else-if="b.t === 'table'" class="table-wrap">
        <table>
          <thead><tr><th v-for="(c, j) in b.head" :key="j"><Inl :inl="c" /></th></tr></thead>
          <tbody><tr v-for="(r, j) in b.rows" :key="j"><td v-for="(c, k) in r" :key="k"><Inl :inl="c" /></td></tr></tbody>
        </table>
      </div>
    </template>
  </section>
</template>
