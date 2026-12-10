<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import {
  DAYS_MAX, DAYS_MIN, DEFAULT_DAYS, MUST_VISIT_MAX, NOTE_MAX, PLACE_QUERY_MAX, RANGE_STEPS, addDays, baseCityRowText, defaultTripDate, formatTripDate, maxTripDate, minTripDate,
  isCustomPick, japaneseLang, mustVisitRowText, rangeRowText, splitPicks,
  type City, type Companion, type ConditionValues, type CustomPick, type LatLng, type MustPick, type PlaceSearchItem, type Theme,
} from "@ai-travel/core";
import CustomPlaceDialog from "./CustomPlaceDialog.vue";
import DateSegments from "./DateSegments.vue";
import CoverageMap from "./CoverageMap.vue";

// 메인(조건) 화면 — 시안 v5·설계/디자인/screens/메인.md. 맨 위 제목 + 자연어 입력칸(note, D-055), 조건 줄 6개는
// 처음에 기본값으로 접혀 있고(D-055) 누른 줄만 그 자리에서 큰 질문으로 열린다(D-054). 고르면 아직 기본값인 다음 줄이 열린다.
// 확정은 [루트 만들기] 하나(D-055). 도시는 조건 줄 첫 줄(D-059). 테마 아래 줄 둘(P2): 이동 범위(걷기 적게 포함)·기준 도시.
// P4: 기간 아래 줄은 꼭 갈 곳(장소 이름 검색 콤보박스 + 칩, 최대 3곳, 메인.md 3절). 눌러야만 열리고 순차 열림에서 건너뛴다.
const props = defineProps<{
  cities: City[]; disabled: boolean; submitting: boolean;
  searchPlaces: (city: string, q: string, signal?: AbortSignal) => Promise<PlaceSearchItem[]>;
}>();
const form = defineModel<ConditionValues>({ required: true });
/** 사용자가 고른 조건 줄(city·trip_date·duration·themes). 없으면 "· 기본"을 보인다. */
const chosen = defineModel<string[]>("chosen", { required: true });
/** 고른 꼭 갈 곳(이름까지). 접힌 줄·칩이 이름을 보여야 해서 화면을 오가도 App이 들고 있다. form.must_visit = 이 중 우리 장소의 id(순서대로).
 * 지도에서 고른 곳(D-081)도 같은 줄에 섞인다: 구글 이름은 이 화면 메모리에만 있고 저장하지 않는다(D-083). */
const places = defineModel<MustPick[]>("places", { required: true });
const emit = defineEmits<{ submit: []; example: [] }>();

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
const themesText = computed(() => THEMES.filter(([t]) => form.value.themes.includes(t)).map(([, l]) => l).join(", "));
const label = <T,>(list: [T, string][], v: T) => list.find(([k]) => k === v)?.[1] ?? "";

const STEPS = [
  { key: "city", k: "도시", q: "어느 도시로 가나요?" },
  { key: "trip_date", k: "여행 날짜", q: "언제 가나요?" },
  { key: "duration", k: "기간", q: "얼마나 다니나요?" },
  { key: "must_visit", k: "꼭 갈 곳", q: "꼭 가고 싶은 곳이 있나요?" },
  { key: "themes", k: "테마", q: "무엇을 하고 싶나요?", hint: "여러 개 고를 수 있어요." },
  { key: "range", k: "이동 범위", q: "얼마나 넓게 다닐까요?" },
  { key: "base_city", k: "기준 도시", q: "어디를 중심으로 찾을까요?" },
] as const;
const BASE_CITIES: [ConditionValues["base_city"], string, string?][] = [["auto", "자동", "알아서 정해요."], ["osaka", "오사카"]];
const MORE = STEPS.length;
const MUST = STEPS.findIndex((s) => s.key === "must_visit");
const DAY_CHOICES = Array.from({ length: DAYS_MAX - DAYS_MIN + 1 }, (_, i) => DAYS_MIN + i); // 2~7일
const durationText = computed(() => form.value.duration === "half" ? "반나절"
  : form.value.duration === "multi" ? `여러 날 · ${form.value.days ?? DEFAULT_DAYS}일` : "하루");
const stepValue = computed(() => [
  cityName.value, formatTripDate(form.value.trip_date), durationText.value,
  mustVisitRowText(places.value.map((p) => p.name_ko)), themesText.value,
  rangeRowText(form.value).text, baseCityRowText(form.value.base_city).text,
]);
/** 접힌 줄에 "· 기본"을 붙일지: 이동 범위·기준 도시는 값이 기본일 때(둘 다 기본/자동), 나머지는 아직 안 골랐을 때.
 * 꼭 갈 곳은 값("없음")이 이미 기본 상태를 말해 붙이지 않는다(메인.md T9). */
const stepDflt = computed(() => STEPS.map((s) => s.key === "must_visit" ? false : s.key === "range" ? rangeRowText(form.value).dflt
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
  const cityChanged = key === "city" && v !== form.value.city;
  form.value[key] = v;
  if (key === "city") form.value.base_city = "auto"; // 도시를 고르면 기준 도시는 자동으로 돌아간다
  if (cityChanged) clearForCity();
  mark(key);
  go(STEPS.findIndex((s, n) => n > i && s.key !== "must_visit" && !chosen.value.includes(s.key))); // 꼭 갈 곳은 눌러야만 열린다
}
// ───── 기간·여러 날(P5, 메인.md 3절 추천안 A): "여러 날"을 눌러도 질문이 닫히지 않고 같은 질문 안에 일수 줄이 나타난다 ─────
const daysMsg = ref(""); // 일수 줄이 나타날 때 한 번 읽는 숨은 알림
/** 반나절·하루: 일수를 비우고 지금까지처럼 다음 줄로. 여러 날: 처음 누르면 3일을 미리 골라(요청이 422로 거절되지 않게) 질문을 연 채 두고,
 * 이미 여러 날이면 아무것도 바꾸지 않는다(일수 유지, 질문 안 닫힘). */
function pickDuration(i: number, v: ConditionValues["duration"]) {
  if (v !== "multi") {
    form.value.days = null;
    daysMsg.value = "";
    pick(i, "duration", v);
    return;
  }
  if (form.value.duration === "multi") return;
  form.value.duration = "multi";
  form.value.days = DEFAULT_DAYS;
  mark("duration");
  daysMsg.value = `여행 일수를 골라 주세요. 지금은 ${DEFAULT_DAYS}일이에요.`;
}
/** 일수 버튼(3일 포함): 일수를 정하고 질문을 닫아 다음 기본값 줄을 연다. */
function pickDays(i: number, n: number) {
  form.value.days = n;
  mark("duration");
  daysMsg.value = "";
  go(STEPS.findIndex((s, k) => k > i && s.key !== "must_visit" && !chosen.value.includes(s.key)));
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

// ───── 꼭 갈 곳(P4, 메인.md 3절): 장소 이름 검색 콤보박스 + 고른 칩 ─────
const SEARCH_DELAY_MS = 250;
const MSG_CAP = `${MUST_VISIT_MAX}곳까지 고를 수 있어요. 더 고르려면 하나를 빼 주세요.`;
const MSG_ERROR = "장소를 불러오지 못했어요. 잠시 뒤 다시 입력해 주세요.";
const MSG_CLEARED = "도시를 바꿔서 꼭 갈 곳을 비웠어요.";
const THEME_NAME: Record<Theme, string> = { sight: "관광지", food: "맛집", cafe: "카페" };
const query = ref("");
const results = ref<PlaceSearchItem[]>([]);
const searched = ref(""); // 마지막으로 끝난 검색어(0건 안내에 그대로 쓴다)
const phase = ref<"idle" | "loading" | "ok" | "empty" | "error">("idle");
const listOpen = ref(false);
const active = ref(-1);
const announce = ref(""); // 눈에 안 보이는 role="status" 한 곳(같은 문구를 두 번 읽지 않게 알림은 여기서만)
const cityCleared = ref(false);
const composing = ref(false);
// v-for 안이라 문자열 ref는 배열이 되므로 함수 ref로 잡는다
let mvBox: HTMLElement | undefined;
let mvInput: HTMLInputElement | undefined;
const cache = new Map<string, PlaceSearchItem[]>(); // 화면 메모리에만(저장 없음)
let timer: ReturnType<typeof setTimeout> | undefined;
let ctl: AbortController | undefined;
let seq = 0;

const isPicked = (id: string) => places.value.some((p) => p.id === id);
const atCap = computed(() => places.value.length >= MUST_VISIT_MAX);
/** 보이는 안내 한 줄(role 없음): 오류 > 0건 > 3개 상한. */
const mvMessage = computed(() => phase.value === "error" ? MSG_ERROR
  : phase.value === "empty" ? `'${searched.value}'에 맞는 등록된 장소가 없어요. 이름을 짧게 쓰거나 다르게 써 보세요.`
  : atCap.value ? MSG_CAP : "");
const subLine = (p: PlaceSearchItem) => `${THEME_NAME[p.theme]}${p.area ? ` · ${p.area}` : ""}`;

function setPlaces(list: MustPick[]) {
  places.value = list;
  form.value.must_visit = splitPicks(list).ids;
}
function cancelSearch() {
  clearTimeout(timer);
  ctl?.abort();
  ctl = undefined;
  seq++; // 이미 떠난 요청의 늦은 응답은 버린다
}
function resetSearch() {
  cancelSearch();
  query.value = "";
  results.value = [];
  searched.value = "";
  phase.value = "idle";
  listOpen.value = false;
  active.value = -1;
}
/** 도시가 바뀌면 옛 도시의 장소 id는 새 도시에 못 보내니 비운다(고른 것이 있었을 때만 안내, 메인.md 상태 ⑥). */
function clearForCity() {
  resetSearch();
  if (!places.value.length) return;
  setPlaces([]);
  cityCleared.value = true;
  announce.value = MSG_CLEARED;
}
// 다른 조건을 바꾸면 ⑥ 안내는 사라진다(도시·꼭 갈 곳·메모는 제외). 동기로 돌려 pick()이 곧바로 켜는 안내를 지우지 않게 한다
watch(() => { const { city: _c, must_visit: _m, note: _n, ...rest } = form.value; return JSON.stringify(rest); },
  () => { cityCleared.value = false; }, { flush: "sync" });

function onMvInput(e: Event) {
  query.value = (e.target as HTMLInputElement).value;
  if (!composing.value) schedule();
}
function onCompositionEnd(e: Event) {
  composing.value = false;
  query.value = (e.target as HTMLInputElement).value;
  schedule();
}
function schedule() {
  cancelSearch();
  const q = query.value.trim();
  if (!q) {
    results.value = [];
    phase.value = "idle";
    listOpen.value = false;
    active.value = -1;
    return;
  }
  if (phase.value === "empty" || phase.value === "error") phase.value = "idle"; // 새 검색어가 오면 옛 0건·오류 안내는 내린다
  timer = setTimeout(() => void search(q), SEARCH_DELAY_MS);
}
function show(items: PlaceSearchItem[], q: string) {
  results.value = items;
  searched.value = q;
  active.value = -1;
  phase.value = items.length ? "ok" : "empty";
  listOpen.value = items.length > 0;
  announce.value = items.length ? `검색 결과 ${items.length}곳` : mvMessage.value;
}
async function search(q: string) {
  const key = `${form.value.city}\0${q}`;
  const hit = cache.get(key);
  if (hit) { show(hit, q); return; }
  const my = ++seq;
  ctl = new AbortController();
  phase.value = "loading"; // ② "찾는 중…"(이전 결과는 그대로 두고 아래에 붙인다, 화면 읽기에는 알리지 않음)
  try {
    const items = await props.searchPlaces(form.value.city, q, ctl.signal);
    if (my !== seq) return;
    cache.set(key, items);
    show(items, q);
  } catch {
    if (my !== seq) return; // 취소됐거나 옛 응답
    phase.value = "error";
    announce.value = MSG_ERROR;
  }
}
function addPlace(item: PlaceSearchItem) {
  if (isPicked(item.id)) return; // 이미 고른 곳은 반응 없음(빼려면 칩의 ×)
  if (atCap.value) { announce.value = MSG_CAP; return; }
  const next = [...places.value, item];
  setPlaces(next);
  announce.value = `${item.name_ko}, 꼭 갈 곳에 넣었어요. (${next.length}/${MUST_VISIT_MAX})`; // 부모가 다시 그리기 전이라 places는 아직 옛 값
}
async function removePlace(i: number) {
  const gone = places.value[i];
  const next = places.value.filter((_, n) => n !== i);
  setPlaces(next);
  announce.value = `${gone.name_ko}, 꼭 갈 곳에서 뺐어요. (${next.length}/${MUST_VISIT_MAX})`;
  await nextTick(); // 초점: 다음 칩 × → 마지막이었으면 앞 칩 × → 칩이 없으면 검색 입력칸
  const xs = mvBox?.querySelectorAll<HTMLElement>("[data-chip-x]");
  (xs?.[Math.min(i, next.length - 1)] ?? mvInput)?.focus();
}
// ───── 지도에서 고르기(D-081): 모달 지도 창. 3곳 차면 aria-disabled(초점은 받음)이고 눌러도 열리지 않는다 ─────
const pickDlg = ref<InstanceType<typeof CustomPlaceDialog>>();
let mapBtn: HTMLButtonElement | undefined; // v-for 안이라 함수 ref로 잡는다
const cityCenter = computed<LatLng>(() => {
  const b = props.cities.find((c) => c.code === form.value.city)?.bbox;
  return b ? { lat: (b.min_lat + b.max_lat) / 2, lng: (b.min_lng + b.max_lng) / 2 } : { lat: 34.6662, lng: 135.5013 };
});
function openPicker() {
  if (atCap.value) { announce.value = MSG_CAP; return; }
  pickDlg.value?.open(mapBtn ?? null);
}
function addCustom(pick: CustomPick) {
  if (atCap.value) return;
  const next = [...places.value, pick];
  setPlaces(next);
  announce.value = `${pick.name_ko}, 꼭 갈 곳에 넣었어요. (${next.length}/${MUST_VISIT_MAX})`;
}
const hasCustom = computed(() => places.value.some(isCustomPick));
function onMvKey(e: KeyboardEvent) {
  if (e.isComposing) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    if (!results.value.length) return;
    e.preventDefault();
    const last = results.value.length - 1;
    active.value = !listOpen.value ? 0 : e.key === "ArrowDown" ? Math.min(active.value + 1, last) : Math.max(active.value - 1, 0);
    listOpen.value = true;
  } else if (e.key === "Enter") {
    e.preventDefault(); // 폼 제출 막음
    const item = listOpen.value ? results.value[active.value] : undefined;
    if (item) addPlace(item);
  } else if (e.key === "Escape" && listOpen.value) {
    e.stopPropagation(); // 목록만 닫는다(입력 글자는 그대로). 닫혀 있으면 질문 접기가 이어서 처리
    listOpen.value = false;
    active.value = -1;
  }
}
onBeforeUnmount(cancelSearch);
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
            <template v-else-if="s.key === 'duration'">
              <div class="opts three" role="group" aria-labelledby="q">
                <button v-for="[v, a, b] in [['half', '반나절', '약 4시간'], ['full', '하루', '약 8시간'], ['multi', '여러 날', '2~7일']] as const" :key="v" type="button"
                        class="opt" :class="{ on: form.duration === v }" :aria-pressed="form.duration === v" :data-testid="`opt-${v}`"
                        @click="pickDuration(i, v)"><span class="a">{{ a }}</span><span class="b">{{ b }}</span></button>
              </div>
              <div v-if="form.duration === 'multi'" class="opts days" role="group" aria-label="여행 일수" data-testid="days-group">
                <button v-for="n in DAY_CHOICES" :key="n" type="button" class="opt day" :class="{ on: form.days === n }"
                        :aria-pressed="form.days === n" :data-testid="`days-${n}`" @click="pickDays(i, n)"><span class="a">{{ n }}일</span></button>
              </div>
            </template>
            <div v-else-if="s.key === 'must_visit'" :ref="(el) => { mvBox = (el ?? undefined) as HTMLElement | undefined; }" class="mv" role="group" aria-labelledby="q">
              <div v-if="places.length" class="mv-chips" role="group" aria-label="고른 꼭 갈 곳">
                <span v-for="(p, n) in places" :key="p.id" class="mv-chip" :class="{ custom: isCustomPick(p) }" data-testid="mv-chip">
                  <svg v-if="isCustomPick(p)" class="mv-pin" width="14" height="18" viewBox="0 0 14 18" aria-hidden="true" data-testid="mv-pin"><path d="M7 0C3.1 0 0 3 0 6.8 0 11.6 7 18 7 18s7-6.400 7-11.200C14 3 10.900 0 7 0zm0 9.500a2.700 2.700 0 1 1 0-5.400 2.700 2.700 0 0 1 0 5.400z" /></svg>
                  <span class="mv-chip-name" :lang="isCustomPick(p) ? japaneseLang(p.name_ko) : undefined">{{ p.name_ko }}</span><span v-if="isCustomPick(p)" class="sr">, 지도에서 고른 곳</span>
                  <button type="button" class="mv-chip-x" data-chip-x data-testid="mv-chip-x" :aria-label="`${p.name_ko} 빼기`"
                          @click="removePlace(n)"><span aria-hidden="true">×</span></button>
                </span>
              </div>
              <p v-if="hasCustom" class="mv-src" data-testid="mv-src">Google Maps</p>
              <input :ref="(el) => { mvInput = (el ?? undefined) as HTMLInputElement | undefined; }" class="mv-input" type="text" role="combobox" autocomplete="off" :value="query" :maxlength="PLACE_QUERY_MAX"
                     placeholder="장소 이름으로 찾기" aria-label="꼭 갈 곳 장소 이름 검색" aria-autocomplete="list"
                     :aria-expanded="listOpen" aria-controls="mv-list"
                     :aria-activedescendant="listOpen && active >= 0 ? `mv-opt-${active}` : undefined" data-testid="mv-input"
                     @input="onMvInput" @compositionstart="composing = true" @compositionend="onCompositionEnd" @keydown="onMvKey">
              <ul v-if="listOpen && results.length" id="mv-list" class="mv-list" role="listbox" aria-multiselectable="true" aria-label="검색 결과">
                <li v-for="(r, n) in results" :id="`mv-opt-${n}`" :key="r.id" class="mv-opt" role="option" data-testid="mv-option"
                    :class="{ on: isPicked(r.id), cur: n === active, off: atCap && !isPicked(r.id) }" :aria-selected="isPicked(r.id)"
                    :aria-disabled="atCap && !isPicked(r.id) ? 'true' : undefined" @mousedown.prevent @click="addPlace(r)">
                  <span class="mv-opt-text"><span class="mv-opt-name">{{ r.name_ko }}</span><span class="mv-opt-sub">{{ subLine(r) }}</span></span>
                  <span v-if="isPicked(r.id)" class="mv-opt-on">✓ 선택됨</span>
                </li>
              </ul>
              <p v-if="phase === 'loading'" class="mv-line" data-testid="mv-loading">찾는 중…</p>
              <p v-if="mvMessage" class="mv-line" data-testid="mv-msg">{{ mvMessage }}</p>
              <p v-if="phase === 'empty' && !atCap" class="mv-line" data-testid="mv-map-hint">찾는 곳이 없으면 지도에서 직접 고를 수 있어요.</p>
              <button :ref="(el) => { mapBtn = (el ?? undefined) as HTMLButtonElement | undefined; }" type="button" class="mv-map" aria-haspopup="dialog" :aria-disabled="atCap ? 'true' : undefined" data-testid="mv-map-open"
                      @click="openPicker">지도에서 고르기</button>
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
            <!-- 꼭 갈 곳: 이름만 말줄임, " 외 N곳"은 줄지 않는다(375 넘침 방지) -->
            <span v-if="s.key === 'must_visit' && places.length" class="v mv-val"><span class="mv-val-name" :lang="isCustomPick(places[0]) ? japaneseLang(places[0].name_ko) : undefined">{{ places[0].name_ko }}</span><span
              v-if="places.length > 1" class="mv-val-more"> 외 {{ places.length - 1 }}곳</span><span v-if="isCustomPick(places[0])" class="mv-val-src" aria-hidden="true">Google Maps</span></span>
            <span v-else class="v">{{ stepValue[i] }}<span v-if="stepDflt[i]" class="d"> · 기본</span></span>
            <span class="chev" aria-hidden="true">›</span>
          </button>
          <p v-if="s.key === 'must_visit' && cityCleared" class="mv-cleared" data-testid="mv-cleared">{{ MSG_CLEARED }}</p>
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

    <p class="sr" role="status" data-testid="days-status">{{ daysMsg }}</p>
    <!-- 꼭 갈 곳 알림은 눈에 안 보이는 이 한 곳에서만 읽는다(보이는 안내 줄에는 role을 달지 않음) -->
    <p class="sr" role="status" data-testid="mv-status">{{ announce }}</p>
    <slot name="check" />
    <button ref="make" class="primary" type="submit" :disabled="!canSubmit" data-testid="submit">
      {{ submitting ? "루트 만드는 중…" : "루트 만들기" }}</button>
    <CoverageMap />
    <CustomPlaceDialog ref="pickDlg" :center="cityCenter" :picked="places" @choose="addCustom" />
  </form>
</template>

<style scoped>
/* 여행 일수 줄(P5): 375에서도 3 × 2 격자, 버튼 44 × 44px 이상 */
.opts.days { grid-template-columns: repeat(3, 1fr); margin-top: var(--space-sm); }
.opt.day { min-height: var(--size-touch); padding: 0 var(--space-sm); }
.opt.day .a { font-size: var(--font-size-lg); }
/* 꼭 갈 곳 줄(메인.md 3절): 375에서 가로 스크롤 0, 누르는 곳은 모두 44px 이상 */
.row .k { white-space: nowrap; }
.row .chev { flex: none; }
.row .v.mv-val { display: flex; justify-content: flex-end; min-width: 0; }
.mv-val-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mv-val-more { flex: none; white-space: nowrap; }
.mv-val-src { flex: none; white-space: nowrap; margin-left: var(--space-sm); font-size: var(--font-size-xs); font-weight: 400; color: var(--color-muted); align-self: center; }
/* 지도에서 고른 곳(D-081): 같은 칩 모양 + 앞의 작은 핀(색만으로 구분하지 않음). 출처 "Google Maps"는 칩 줄 아래 한 번 */
.mv-chip.custom { padding-left: var(--space-sm); gap: var(--space-xs); }
.mv-pin { flex: none; fill: var(--color-route); }
.mv-src { margin: calc(var(--space-xs) * -1) 0 0; font-size: var(--font-size-xs); color: var(--color-muted); }
.mv-map { min-height: var(--size-touch); padding: 0 var(--space-lg); border: 1px solid var(--color-line-input); border-radius: var(--radius-lg); background: var(--color-bg);
  font-size: var(--font-size-base); cursor: pointer; align-self: flex-start; }
.mv-map:hover { background: var(--color-surface); }
.mv-map[aria-disabled="true"] { color: var(--color-muted); background: var(--color-disabled-bg); cursor: default; }
.mv-cleared { margin: 0; padding: var(--space-sm) var(--space-lg); font-size: var(--font-size-sm); color: var(--color-muted); background: var(--color-bg); }
.mv { display: flex; flex-direction: column; gap: var(--space-sm); min-width: 0; }
.mv-chips { display: flex; flex-wrap: wrap; gap: var(--space-sm); }
.mv-chip { display: inline-flex; align-items: center; max-width: 100%; min-height: var(--size-touch); box-sizing: border-box;
  padding-left: var(--space-md); border: 1px solid var(--color-route); background: var(--color-route-soft); border-radius: var(--radius-lg);
  font-size: var(--font-size-base); font-weight: 600; }
.mv-chip-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mv-chip-x { flex: none; width: var(--size-touch); height: var(--size-touch); border: 0; background: transparent; cursor: pointer;
  font-size: var(--font-size-xxl); line-height: 1; color: var(--color-route-ink); }
.mv-input { width: 100%; box-sizing: border-box; min-height: var(--size-touch); padding: 0 var(--space-md); border: 1px solid var(--color-line-input);
  border-radius: var(--radius-lg); font: inherit; font-size: var(--font-size-lg); background: var(--color-bg); color: var(--color-ink); }
.mv-list { list-style: none; margin: 0; padding: 0; border: 1px solid var(--color-line); border-radius: var(--radius-lg); overflow: hidden; }
.mv-list > * + * { border-top: 1px solid var(--color-line); }
.mv-opt { display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); min-height: var(--size-touch);
  box-sizing: border-box; padding: var(--space-sm) var(--space-md); cursor: pointer; background: var(--color-bg); text-align: left; }
.mv-opt:hover, .mv-opt.cur { background: var(--color-surface); }
.mv-opt.cur { outline: 2px solid var(--color-ink); outline-offset: -2px; }
.mv-opt.off { color: var(--color-muted); cursor: default; }
.mv-opt-text { display: flex; flex-direction: column; min-width: 0; }
.mv-opt-name { font-size: var(--font-size-base); font-weight: 600; overflow-wrap: anywhere; }
.mv-opt-sub { font-size: var(--font-size-sm); color: var(--color-muted); overflow-wrap: anywhere; }
.mv-opt-on { flex: none; font-size: var(--font-size-sm); font-weight: 600; color: var(--color-route-ink); white-space: nowrap; }
.mv-line { margin: 0; font-size: var(--font-size-md); color: var(--color-muted); overflow-wrap: anywhere; }
</style>
