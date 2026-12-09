<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import {
  NOTE_MAX, RANGE_STEPS, addDays, baseCityRowText, defaultTripDate, formatTripDate, maxTripDate, minTripDate, rangeRowText,
  type City, type Companion, type ConditionValues, type Theme,
} from "@ai-travel/core";
import DateSegments from "./DateSegments.vue";
import CoverageMap from "./CoverageMap.vue";

// 메인(조건) 화면 — 시안 v5·설계/디자인/screens/메인.md. 맨 위 제목 + 자연어 입력칸(note, D-055), 조건 줄 6개는
// 처음에 기본값으로 접혀 있고(D-055) 누른 줄만 그 자리에서 큰 질문으로 열린다(D-054). 고르면 아직 기본값인 다음 줄이 열린다.
// 확정은 [루트 만들기] 하나(D-055). 도시는 조건 줄 첫 줄(D-059). 테마 아래 줄 둘(P2): 이동 범위(걷기 적게 포함)·기준 도시.
const props = defineProps<{ cities: City[]; disabled: boolean; submitting: boolean }>();
const form = defineModel<ConditionValues>({ required: true });
/** 사용자가 고른 조건 줄(city·trip_date·duration·start_point·themes). 없으면 "· 기본"을 보인다. */
const chosen = defineModel<string[]>("chosen", { required: true });
const emit = defineEmits<{ submit: []; example: [] }>();

const START_KO: Record<string, [string, string]> = {
  namba: ["난바", "도톤보리·신사이바시 쪽"], umeda: ["우메다", "오사카역·키타 쪽"],
};
const THEMES: [Theme, string][] = [["sight", "관광지"], ["food", "맛집"], ["cafe", "카페"]];
const BUDGET: [ConditionValues["budget"], string][] = [["low", "아껴서"], ["mid", "보통"], ["high", "넉넉히"]];
const COMPANION: [Companion, string][] = [["solo", "혼자"], ["friends", "친구"], ["couple", "연인"], ["family", "가족"]];
const LESSER: [ConditionValues["lesser_known"], string][] = [["low", "유명한 곳 위주"], ["mid", "반반"], ["high", "덜 알려진 곳 위주"]];
const PRESETS = ["친구랑 먹방 위주로", "아이와 함께 쉬엄쉬엄", "사진 찍기 좋은 곳 많이"];

const ask = ref<HTMLTextAreaElement>();
const make = ref<HTMLButtonElement>();
const q = ref<HTMLElement[]>([]);
const cur = ref(-1); // -1 = 모두 접힘, 0~4 = 열린 질문, MORE = 더 보기

const tomorrow = defaultTripDate();
const cityName = computed(() => props.cities.find((c) => c.code === form.value.city)?.name_ko ?? "오사카");
const startPoints = computed(() => Object.keys(props.cities.find((c) => c.code === form.value.city)?.start_points
  ?? { namba: 0, umeda: 0 }));
const themesText = computed(() => THEMES.filter(([t]) => form.value.themes.includes(t)).map(([, l]) => l).join(", "));
const label = <T,>(list: [T, string][], v: T) => list.find(([k]) => k === v)?.[1] ?? "";

const STEPS = [
  { key: "city", k: "도시", q: "어느 도시로 가나요?" },
  { key: "trip_date", k: "여행 날짜", q: "언제 가나요?" },
  { key: "duration", k: "기간", q: "얼마나 다니나요?" },
  { key: "start_point", k: "출발", q: "어디서 출발하나요?" },
  { key: "themes", k: "테마", q: "무엇을 하고 싶나요?", hint: "여러 개 고를 수 있어요." },
  { key: "range", k: "이동 범위", q: "얼마나 넓게 다닐까요?" },
  { key: "base_city", k: "기준 도시", q: "어디를 중심으로 찾을까요?" },
] as const;
const BASE_CITIES: [ConditionValues["base_city"], string, string?][] = [["auto", "자동", "알아서 정해요."], ["osaka", "오사카"]];
const MORE = STEPS.length;
const stepValue = computed(() => [
  cityName.value, formatTripDate(form.value.trip_date), form.value.duration === "half" ? "반나절" : "하루",
  START_KO[form.value.start_point]?.[0] ?? form.value.start_point, themesText.value,
  rangeRowText(form.value).text, baseCityRowText(form.value.base_city).text,
]);
/** 접힌 줄에 "· 기본"을 붙일지: 이동 범위·기준 도시는 값이 기본일 때(둘 다 기본/자동), 나머지는 아직 안 골랐을 때 */
const stepDflt = computed(() => STEPS.map((s) => s.key === "range" ? rangeRowText(form.value).dflt
  : s.key === "base_city" ? baseCityRowText(form.value.base_city).dflt : !chosen.value.includes(s.key)));
const more = computed(() => {
  const f = form.value;
  return {
    text: `예산 ${label(BUDGET, f.budget)}${f.companion ? ` · ${label(COMPANION, f.companion)}` : ""}`, // 동행은 고른 때만(기본값 없음)
    dflt: f.budget === "mid" && f.companion === null && f.lesser_known === "mid",
  };
});
const dateSeg = ref<InstanceType<typeof DateSegments>>();
// v-for 안이라 문자열 ref는 배열이 되므로 함수 ref로 하나만 잡는다
const setDateSeg = (el: unknown) => { dateSeg.value = (el ?? undefined) as InstanceType<typeof DateSegments> | undefined; };
const canSubmit = computed(() => !props.disabled && !props.submitting && form.value.themes.length > 0 && !!form.value.trip_date);

async function go(i: number) {
  cur.value = i;
  await nextTick();
  if (i >= 0 && i < MORE) q.value[0]?.focus(); else if (i < 0) make.value?.focus(); // 줄을 열면 초점이 질문 제목으로(M3)
}
/** 열린 질문을 고르지 않고 접기(Esc, 감사 A25): 그 줄로 초점을 돌려준다. 줄은 접힌 상태 aria-expanded="false". */
const rowEls: HTMLElement[] = [];
async function collapse(i: number) {
  cur.value = -1;
  await nextTick();
  rowEls[i]?.focus();
}
function mark(key: string) { if (!chosen.value.includes(key)) chosen.value = [...chosen.value, key]; }
function pick<K extends keyof ConditionValues>(i: number, key: K, v: ConditionValues[K]) {
  form.value[key] = v;
  if (key === "city") form.value.base_city = "auto"; // 도시를 고르면 기준 도시는 자동으로 돌아간다
  mark(key);
  go(STEPS.findIndex((s, n) => n > i && !chosen.value.includes(s.key)));
}
function toggleTheme(t: Theme) {
  const has = form.value.themes.includes(t);
  if (has && form.value.themes.length === 1) return; // 테마는 하나 이상(계약)
  form.value.themes = has ? form.value.themes.filter((x) => x !== t) : [...form.value.themes, t];
  mark("themes");
}
function grow() {
  const t = ask.value;
  if (!t) return;
  t.style.height = "auto";
  t.style.height = `${t.scrollHeight}px`;
}
function onNote(e: Event) {
  form.value.note = (e.target as HTMLTextAreaElement).value;
  grow();
}
function preset(text: string) {
  form.value.note = text;
  nextTick(grow);
  ask.value?.focus();
}
/** D-055: 입력칸에서 Enter = [루트 만들기]로 초점만(제출은 버튼으로만). 한글 조합 중 Enter는 그대로. */
function onAskKey(e: KeyboardEvent) {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    make.value?.focus();
  }
}
/** [루트 만들기]: 날짜 질문이 열려 있으면 '다른 날짜' 세 칸을 먼저 검사한다(screens/메인.md 3절 "제출 때 검사").
 * 막히면 보내지 않는다(사람 확인도 돌리지 않음). 맞으면 그 날짜로 정하되 다음 질문은 열지 않는다. */
function onSubmit() {
  if (!canSubmit.value) return;
  const r = cur.value === STEPS.findIndex((s) => s.key === "trip_date") ? dateSeg.value?.validate() : null;
  if (r === false) return;
  if (r) { form.value.trip_date = r; mark("trip_date"); }
  emit("submit");
}
/** 칸(시간 입력 등)에서 Enter로 폼이 제출되지 않게: 제출은 [루트 만들기]로만. */
function onFormEnter(e: KeyboardEvent) {
  if ((e.target as Element).tagName === "INPUT") e.preventDefault();
}
</script>

<template>
  <form class="conditions" data-testid="condition-form" @submit.prevent="onSubmit" @keydown.enter="onFormEnter">
    <h1 id="title" class="title" tabindex="-1">어떤 하루를 보낼까요?</h1>
    <div class="ask" @click="ask?.focus()">
      <textarea ref="ask" :value="form.note ?? ''" rows="1" :maxlength="NOTE_MAX" aria-labelledby="title"
                aria-describedby="note-count" placeholder="예: 부모님과 천천히 시장 구경" data-testid="note"
                @input="onNote" @keydown="onAskKey" />
      <span id="note-count" class="count num" :class="{ near: (form.note ?? '').length >= 70 }">{{ (form.note ?? "").length }}/{{ NOTE_MAX }}</span>
    </div>
    <div class="presets">
      <button v-for="p in PRESETS" :key="p" type="button" class="preset" data-testid="preset" @click="preset(p)">{{ p }}</button>
    </div>
    <!-- D-066 ④: 결과 모양을 미리 보는 [예시 루트 보기]는 입력칸 아래 눈에 띄는 상자 한 줄(주 버튼 아래 링크에서 옮김) -->
    <button type="button" class="excard" data-testid="example-link" @click="emit('example')">
      <svg class="excard-ico" width="40" height="16" viewBox="0 0 40 16" aria-hidden="true">
        <line x1="5" y1="8" x2="35" y2="8" /><circle cx="5" cy="8" r="4" /><circle cx="20" cy="8" r="4" /><circle cx="35" cy="8" r="4" />
      </svg>예시 루트 보기<span class="go" aria-hidden="true">›</span></button>

    <div class="conds">
      <p class="conds-h">조건</p>
      <div class="list">
        <template v-for="(s, i) in STEPS" :key="s.key">
          <section v-if="cur === i" class="now" data-testid="question" @keydown.esc.stop="collapse(i)">
            <h2 id="q" :ref="(el) => { if (el) q[0] = el as HTMLElement; }" tabindex="-1">{{ s.q }}</h2>
            <p v-if="'hint' in s" class="hint">{{ s.hint }}</p>
            <div v-if="s.key === 'city'" class="opts three" role="group" aria-labelledby="q">
              <button v-for="c in (cities.length ? cities : [{ code: 'osaka', name_ko: '오사카' }])" :key="c.code" type="button"
                      class="opt" :class="{ on: form.city === c.code }" :aria-pressed="form.city === c.code"
                      @click="pick(i, 'city', c.code as 'osaka')"><span class="a">{{ c.name_ko }}</span></button>
            </div>
            <div v-else-if="s.key === 'trip_date'" class="opts three" role="group" aria-labelledby="q">
              <button v-for="[n, d] in [['내일', tomorrow], ['모레', addDays(tomorrow, 1)]]" :key="n" type="button" class="opt"
                      :class="{ on: form.trip_date === d }" :aria-pressed="form.trip_date === d" @click="pick(i, 'trip_date', d)">
                <span class="a">{{ n }}</span><span class="b">{{ formatTripDate(d) }}</span></button>
              <DateSegments :ref="setDateSeg" :min="minTripDate()" :max="maxTripDate()" @pick="pick(i, 'trip_date', $event)" />
            </div>
            <div v-else-if="s.key === 'duration'" class="opts two" role="group" aria-labelledby="q">
              <button v-for="[v, a, b] in [['half', '반나절', '약 4시간'], ['full', '하루', '약 8시간']] as const" :key="v" type="button"
                      class="opt" :class="{ on: form.duration === v }" :aria-pressed="form.duration === v" :data-testid="`opt-${v}`"
                      @click="pick(i, 'duration', v)"><span class="a">{{ a }}</span><span class="b">{{ b }}</span></button>
            </div>
            <div v-else-if="s.key === 'start_point'" class="opts two" role="group" aria-labelledby="q">
              <button v-for="sp in startPoints" :key="sp" type="button" class="opt" :class="{ on: form.start_point === sp }"
                      :aria-pressed="form.start_point === sp" @click="pick(i, 'start_point', sp as 'namba' | 'umeda')">
                <span class="a">{{ START_KO[sp]?.[0] ?? sp }}</span><span class="b">{{ START_KO[sp]?.[1] }}</span></button>
            </div>
            <div v-else-if="s.key === 'range'" class="opts one" role="group" aria-labelledby="q">
              <!-- 걷기 적게: 단계 위에 켜고 끄는 상자(질문을 닫지 않음) -->
              <button type="button" class="opt walk" :class="{ on: form.less_walking }" :aria-pressed="form.less_walking"
                      aria-describedby="walk-d" data-testid="less-walking" @click="form.less_walking = !form.less_walking">
                <span class="a">걷기 적게</span><span id="walk-d" class="b">걷는 구간을 줄여서 찾아요.</span></button>
              <button v-for="[v, a, b] in RANGE_STEPS" :key="v" type="button" class="opt" :class="{ on: form.range === v }"
                      :aria-pressed="form.range === v" :aria-describedby="`range-d-${v}`" :data-testid="`range-${v}`"
                      @click="pick(i, 'range', v)"><span class="a">{{ a }}</span><span :id="`range-d-${v}`" class="b">{{ b }}</span></button>
            </div>
            <div v-else-if="s.key === 'base_city'" class="opts three" role="group" aria-labelledby="q">
              <button v-for="[v, a, b] in BASE_CITIES" :key="v" type="button" class="opt" :class="{ on: form.base_city === v }"
                      :aria-pressed="form.base_city === v" :aria-describedby="b ? `base-d-${v}` : undefined"
                      @click="pick(i, 'base_city', v)"><span class="a">{{ a }}</span><span v-if="b" :id="`base-d-${v}`" class="b">{{ b }}</span></button>
            </div>
            <div v-else class="opts three" role="group" aria-labelledby="q">
              <button v-for="[t, l] in THEMES" :key="t" type="button" class="opt" :class="{ on: form.themes.includes(t) }"
                      :aria-pressed="form.themes.includes(t)" :data-testid="`theme-${t}`" @click="toggleTheme(t)">
                <span class="a">{{ l }}</span></button>
            </div>
          </section>
          <button v-else :ref="(el) => { if (el) rowEls[i] = el as HTMLElement; }" type="button" class="row"
                  :class="{ dflt: stepDflt[i] }" :aria-expanded="false"
                  data-testid="cond-row" @click="go(i)">
            <span class="k">{{ s.k }}</span>
            <span class="v">{{ stepValue[i] }}<span v-if="stepDflt[i]" class="d"> · 기본</span></span>
            <span class="chev" aria-hidden="true">›</span>
          </button>
        </template>
        <button type="button" class="row" :class="{ dflt: more.dflt }" :aria-expanded="cur === MORE" aria-controls="more-panel"
                data-testid="cond-row" @click="go(cur === MORE ? -1 : MORE)">
          <span class="k">더 보기</span>
          <span class="v">{{ more.text }}<span v-if="more.dflt" class="d"> · 기본</span></span>
          <span class="chev" aria-hidden="true">{{ cur === MORE ? "⌃" : "›" }}</span>
        </button>
        <div v-if="cur === MORE" id="more-panel" class="more-panel">
          <div class="field">
            <span id="lab-budget" class="lab">예산</span>
            <div class="seg" role="group" aria-labelledby="lab-budget">
              <button v-for="[v, l] in BUDGET" :key="v" type="button" :aria-pressed="form.budget === v" @click="form.budget = v">{{ l }}</button>
            </div>
          </div>
          <div class="field">
            <span id="lab-companion" class="lab">동행</span>
            <div class="seg" role="group" aria-labelledby="lab-companion">
              <button v-for="[v, l] in COMPANION" :key="v" type="button" :aria-pressed="form.companion === v"
                      :data-testid="`companion-${v}`" @click="form.companion = form.companion === v ? null : v">{{ l }}</button>
            </div>
          </div>
          <div class="field">
            <span id="lab-lesser" class="lab">덜 알려진 곳 비율</span>
            <div class="seg" role="group" aria-labelledby="lab-lesser">
              <button v-for="[v, l] in LESSER" :key="v" type="button" :aria-pressed="form.lesser_known === v"
                      @click="form.lesser_known = v">{{ l }}</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <slot name="check" />
    <button ref="make" class="primary" type="submit" :disabled="!canSubmit" data-testid="submit">
      {{ submitting ? "루트 만드는 중…" : "루트 만들기" }}</button>
    <CoverageMap />
  </form>
</template>
