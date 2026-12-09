<script setup lang="ts">
import { computed } from "vue";
import { COVERAGE_REGIONS, coverageDetail, coverageSummary, type CoverageRegion } from "@ai-travel/core";
// 메인 화면 "추천 범위" — 일본 지도에 루트를 추천하는 권역을 칠한다(설계/디자인/screens/메인.md 7절).
// 무엇을 칠할지는 core COVERAGE_REGIONS 하나만 정한다. 그림은 손으로 단순화한 윤곽(외부 요청 없음, 구글 지도 아님).
const props = withDefaults(defineProps<{ regions?: readonly CoverageRegion[] }>(), { regions: () => COVERAGE_REGIONS });
const summary = computed(() => coverageSummary(props.regions));
const detail = computed(() => coverageDetail(props.regions));
// 경위도(Natural Earth 윤곽을 보고 손으로 줄인 점) → x=(경도-129.2)×20, y=(45.8-위도)×25. 오키나와는 오른쪽 아래 상자로 옮겨 그림.
const PATH: Record<string, string> = {
  hokkaido: "M218 109L230 100L240 100L236 88L248 80L281 97L284 88L304 71L328 63L318 55L322 36L302 45L284 35L268 22L254 7L249 13L248 45L242 64L236 65L225 61L226 71L213 84L218 98Z",
  tohoku: "M223 114L234 107L245 109L247 132L257 154L254 164L248 172L246 188L235 189L235 200L235 220L232 222L222 220L208 221L202 221L206 205L213 195L207 181L213 172L217 152L210 146L216 140L215 129L221 117Z",
  kanto: "M232 222L233 252L224 266L213 272L212 263L212 255L209 260L209 266L206 263L199 264L198 266L196 260L190 249L186 240L190 225L202 221L208 221L222 220Z",
  chubu: "M207 181L205 190L197 196L187 211L181 216L173 219L160 226L155 224L156 217L163 207L154 210L150 215L151 222L148 230L141 238L138 240L135 246L137 254L131 257L125 256L132 260L142 254L144 265L148 267L150 270L153 269L154 277L156 280L171 279L180 280L184 271L191 280L193 280L199 272L198 266L196 260L190 249L186 240L190 225L202 221L206 205L213 195Z",
  kansai: "M125 256L132 260L142 254L144 265L148 267L150 270L149 271L147 277L152 282L154 284L153 288L140 294L138 299L136 302L131 309L123 302L119 297L119 289L124 282L125 279L120 278L115 279L109 275L103 276L104 269L105 255L109 254L113 254L119 251L121 251L124 257Z",
  "chugoku-shikoku": "M105 255L100 256L89 257L82 259L78 256L76 255L69 259L58 272L53 277L44 284L35 286L34 295L41 296L52 295L60 291L65 286L67 290L84 284L95 280L100 280L103 276L104 269ZM97 286L93 288L89 292L82 296L76 292L71 299L64 309L56 311L67 315L70 323L76 327L82 310L87 307L99 314L109 297L108 292L108 290L103 288Z",
  kyushu: "M35 296L36 302L40 305L50 305L48 314L54 314L55 321L50 330L49 335L45 348L43 360L29 370L33 360L31 355L27 355L28 364L22 364L21 352L20 345L24 340L27 332L28 327L27 324L25 320L20 316L17 324L13 326L11 331L9 320L7 311L15 307L19 305L24 304L27 299Z",
  okinawa: "M249 318L252 316L254 310L257 305L262 299L261 297L255 302L253 304L251 309L249 315ZM200 351L205 352L204 348L201 348ZM177 361L182 360L181 355L178 357Z",
};
</script>

<template>
  <details class="coverage" data-testid="coverage">
    <summary class="cov-sum"><span>{{ summary }}</span><span class="chev" aria-hidden="true">›</span></summary>
    <div class="cov-body">
      <svg class="cov-map" viewBox="0 0 336 376" role="img" aria-labelledby="cov-detail">
        <rect class="cov-inset" x="166" y="290" width="106" height="82" rx="4" />
        <path v-for="r in regions" :key="r.id" :d="PATH[r.id]" class="cov-region" :class="{ on: r.included }"
              :data-region="r.id" :data-included="r.included" />
      </svg>
      <p id="cov-detail" class="cov-detail" data-testid="coverage-detail">{{ detail }}</p>
      <p class="cov-legend"><span class="sw on" aria-hidden="true" />칠한 곳 = 루트를 추천하는 곳<template v-if="regions.some((r) => !r.included)">
        <span class="sw" aria-hidden="true" />점선 = 아직 안 되는 곳</template></p>
    </div>
  </details>
</template>

<style scoped>
.coverage { margin-top: var(--space-lg); border-top: 1px solid var(--color-line); }
.cov-sum { display: flex; align-items: center; justify-content: space-between; min-height: var(--size-touch); color: var(--color-muted); font-size: var(--font-size-md); cursor: pointer; list-style: none; }
.cov-sum::-webkit-details-marker { display: none; }
.chev { font-size: var(--font-size-xl); transition: rotate 0.15s; }
.coverage[open] .chev { rotate: 90deg; }
.cov-body { padding-bottom: var(--space-lg); }
.cov-map { display: block; width: 100%; max-width: 280px; height: auto; margin: 0 auto; }
.cov-inset { fill: none; stroke: var(--color-line-input); stroke-width: 1; stroke-dasharray: 3 3; }
.cov-region { fill: var(--color-surface); stroke: var(--color-line-input); stroke-width: 1.5; stroke-dasharray: 4 3; stroke-linejoin: round; }
.cov-region.on { fill: var(--color-route-soft); stroke: var(--color-route); stroke-dasharray: none; }
.cov-detail { margin: var(--space-md) 0 0; font-size: var(--font-size-md); }
.cov-legend { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-xs) var(--space-sm); margin: var(--space-sm) 0 0; color: var(--color-muted); font-size: var(--font-size-sm); }
.sw { display: inline-block; width: var(--space-lg); height: var(--space-md); border: 1.5px dashed var(--color-line-input); border-radius: var(--radius-sm); background: var(--color-surface); }
.sw.on { border: 1.5px solid var(--color-route); background: var(--color-route-soft); }
@media (prefers-reduced-motion: reduce) { .chev { transition: none; } }
</style>
