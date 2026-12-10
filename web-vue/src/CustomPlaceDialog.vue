<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import {
  cleanCustomName, createPlacePicker, customKey, isCustomPick, isDuplicateCustom, isQuotaError, japaneseLang,
  type CustomPick, type LatLng, type MustPick, type PickedPlace, type PlacePicker, type PlaceSuggestion,
} from "@ai-travel/core";

// 지도에서 꼭 갈 곳 고르기 창(D-081 2-JS안, 메인.md 3절 "꼭 갈 곳 지도에서 고르기"). 구글 지도·장소 검색은 처음 열 때만 불러온다(J9).
// 고른 곳의 구글 이름은 이 창과 부모의 화면 메모리에만 있고 어디에도 보관하지 않는다(D-083).
const props = defineProps<{
  center: LatLng; // 지금 고른 도시의 가운데
  picked: readonly MustPick[]; // 이미 고른 칩(같은 곳 비교)
  factory?: typeof createPlacePicker; // 시험에서 가짜 구글로 바꾼다
}>();
const emit = defineEmits<{ choose: [pick: CustomPick] }>();

const SLOW_MS = 8000;
const SEARCH_DELAY_MS = 250;
const CITY_ZOOM = 12;
const T = {
  loading: "지도를 불러오는 중…", slow: "지도를 불러오는 데 시간이 걸리고 있어요. 잠시만 기다려 주세요.",
  failed: "지도를 불러오지 못했어요. 연결을 확인하고 다시 시도해 주세요.",
  offline: "인터넷에 연결되어 있지 않아요. 연결한 뒤 다시 시도해 주세요.",
  unavailable: "지금은 지도에서 고를 수 없어요. 장소 이름으로 찾아 주세요.",
  hint: "검색하거나 지도의 장소 아이콘을 눌러 골라 주세요.", barLoading: "불러오는 중…",
  infoFail: "이 장소의 정보를 불러오지 못했어요. 다른 곳을 눌러 보세요.", unusable: "이 장소는 고를 수 없어요. 다른 곳을 눌러 보세요.",
  dup: "이미 꼭 갈 곳에 넣은 곳이에요.", searchFail: "장소를 불러오지 못했어요. 잠시 뒤 다시 입력해 주세요.",
};

type Phase = "loading" | "slow" | "ready" | "failed" | "offline" | "unavailable";
type Sel = { kind: "none" | "loading" | "fail" | "unusable" } | { kind: "ok" | "dup"; pick: CustomPick };

const shown = ref(false);
const dlg = ref<HTMLDialogElement>();
const title = ref<HTMLElement>();
const stateEl = ref<HTMLElement>();
const mapEl = ref<HTMLElement>();
const input = ref<HTMLInputElement>();
const phase = ref<Phase>("loading");
const sel = ref<Sel>({ kind: "none" });
const announce = ref("");
const query = ref("");
const results = ref<PlaceSuggestion[]>([]);
const listOpen = ref(false);
const active = ref(-1);
const searchMsg = ref("");
const composing = ref(false);

let picker: PlacePicker | undefined;
let loadingNow = false;
let dead = false; // 인증 실패: 키·허용 주소 문제라 다시 시도해도 같다
let usedCenter = "";
let opener: HTMLElement | null = null;
let slowTimer: ReturnType<typeof setTimeout> | undefined;
let searchTimer: ReturnType<typeof setTimeout> | undefined;
let seq = 0;
let selSeq = 0;

const env = import.meta.env;
const keyOk = () => !!env.VITE_GOOGLE_MAPS_BROWSER_KEY && !!env.VITE_GOOGLE_PICKER_MAP_ID;
const centerKey = () => `${props.center.lat},${props.center.lng}`;
const customs = computed(() => props.picked.filter(isCustomPick));
const stateText = computed(() => (phase.value === "ready" ? "" : T[phase.value]));
const canRetry = computed(() => phase.value === "failed" || phase.value === "offline");
const ready = computed(() => phase.value === "ready");

function say(m: string) { announce.value = m; }
/** 불러오기 실패·쓸 수 없음일 때 초점을 상태 문구로(스크린 리더가 읽고, 눌러서 사라진 버튼 때문에 body로 빠지지 않게). */
async function focusState() { await nextTick(); stateEl.value?.focus(); }
/** 장소 요청이 쿼터 초과면 다시 해도 같으므로 ⑫ 상태로(인증 실패와 같은 취급). */
function deadIfQuota(e: unknown): boolean {
  if (!isQuotaError(e)) return false;
  dead = true; phase.value = "unavailable"; say(T.unavailable); void focusState();
  return true;
}
function retry() { stateEl.value?.focus(); void ensure(); }

async function ensure() {
  if (dead) { phase.value = "unavailable"; void focusState(); return; }
  if (picker) {
    phase.value = "ready";
    if (usedCenter !== centerKey()) { picker.recenter(props.center, CITY_ZOOM); usedCenter = centerKey(); } // 그사이 도시를 바꿨으면 새 중심으로
    return;
  }
  if (!keyOk()) { phase.value = "unavailable"; say(T.unavailable); void focusState(); return; }
  if (!navigator.onLine) { phase.value = "offline"; say(T.offline); void focusState(); return; }
  if (loadingNow) return;
  loadingNow = true;
  phase.value = "loading";
  say(T.loading);
  slowTimer = setTimeout(() => { if (phase.value === "loading") phase.value = "slow"; }, SLOW_MS);
  try {
    const make = props.factory ?? createPlacePicker;
    const p = await make(mapEl.value!, {
      apiKey: env.VITE_GOOGLE_MAPS_BROWSER_KEY, mapId: env.VITE_GOOGLE_PICKER_MAP_ID, center: props.center, zoom: CITY_ZOOM,
      onAuthFailure: () => { dead = true; picker = undefined; phase.value = "unavailable"; say(T.unavailable); void focusState(); },
      onPlaceClick: (load) => { void takePlace(load); },
    });
    usedCenter = centerKey();
    if (dead) return;
    picker = p;
    phase.value = "ready";
    say("");
  } catch (e) {
    console.error("지도에서 고르기 창 불러오기 실패", e);
    if (!dead) { phase.value = navigator.onLine ? "failed" : "offline"; say(T[phase.value]); void focusState(); }
  } finally {
    loadingNow = false;
    clearTimeout(slowTimer);
  }
}

/** 마우스·키보드 환경에서만 준비되면 초점을 검색칸으로(터치는 화면 키보드가 지도를 덮지 않게 옮기지 않음). */
function focusSearchIfIdle() {
  if (window.matchMedia?.("(pointer: coarse)").matches) return;
  const a = document.activeElement;
  if (!a || a === document.body || a === title.value) input.value?.focus();
}
watch(ready, async (r) => { if (r) { await nextTick(); focusSearchIfIdle(); } });

async function open(from: HTMLElement | null) {
  opener = from ?? (document.activeElement as HTMLElement | null);
  sel.value = { kind: "none" };
  shown.value = true; // 처음 열 때 창 안 DOM을 만든다(첫 화면에는 지도 창의 글자도 없다)
  await nextTick();
  const d = dlg.value!;
  if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", "");
  title.value?.focus();
  void ensure();
}
function close() {
  const d = dlg.value!;
  if (typeof d.close === "function") d.close(); else { d.removeAttribute("open"); onClose(); }
}
/** 닫으면 고르지 않은 것은 버리고(저장 안 함) 초점은 연 버튼으로(접근성 M8). */
function onClose() {
  cancelSearch();
  sel.value = { kind: "none" };
  selSeq++;
  query.value = "";
  results.value = [];
  listOpen.value = false;
  active.value = -1;
  searchMsg.value = "";
  picker?.clearPin();
  picker?.endSession();
  opener?.focus?.();
}
/** Esc 두 단계: 제안 목록이 열려 있으면 목록만 닫는다(입력 글자는 그대로). */
function onCancel(e: Event) {
  if (listOpen.value) { e.preventDefault(); closeList(); }
}
function closeList() { listOpen.value = false; active.value = -1; }

// ───── 검색(제안 목록) ─────
function cancelSearch() { clearTimeout(searchTimer); seq++; }
function onInput(e: Event) {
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
  searchMsg.value = "";
  const q = query.value.trim();
  if (!q) { results.value = []; closeList(); return; }
  searchTimer = setTimeout(() => void search(q), SEARCH_DELAY_MS);
}
async function search(q: string) {
  if (!picker) return;
  const my = ++seq;
  try {
    const list = await picker.search(q);
    if (my !== seq) return;
    results.value = list;
    active.value = -1;
    listOpen.value = list.length > 0;
    searchMsg.value = list.length ? "" : `'${q}'에 맞는 장소를 찾지 못했어요. 다르게 써 보세요.`;
    say(searchMsg.value);
  } catch (e) {
    if (my !== seq) return;
    console.error("지도 장소 검색 실패", e);
    results.value = [];
    closeList();
    if (deadIfQuota(e)) return;
    searchMsg.value = T.searchFail;
    say(T.searchFail);
  }
}
function onKey(e: KeyboardEvent) {
  if (e.isComposing) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    if (!results.value.length) return;
    e.preventDefault();
    const last = results.value.length - 1;
    active.value = !listOpen.value ? 0 : e.key === "ArrowDown" ? Math.min(active.value + 1, last) : Math.max(active.value - 1, 0);
    listOpen.value = true;
  } else if (e.key === "Enter") {
    e.preventDefault();
    const s = listOpen.value ? results.value[active.value] : undefined;
    if (s) void takeSuggestion(s);
  } else if (e.key === "Escape" && listOpen.value) {
    e.preventDefault();
    e.stopPropagation(); // 창이 닫히지 않게 목록만 닫는다
    closeList();
  }
}

// ───── 장소 고르기 ─────
function toPick(p: PickedPlace): Sel {
  const name = cleanCustomName(p.name);
  if (!name) return { kind: "unusable" };
  const pick: CustomPick = { id: `custom:${p.google_place_id ?? customKey({ name_ko: name, lat: p.lat, lng: p.lng })}`, custom: true,
    name_ko: name, lat: p.lat, lng: p.lng, google_place_id: p.google_place_id };
  return { kind: isDuplicateCustom(customs.value, pick) ? "dup" : "ok", pick };
}
async function takePlace(load: () => Promise<PickedPlace>) {
  const my = ++selSeq;
  sel.value = { kind: "loading" };
  say(T.barLoading);
  try {
    const p = await load();
    if (my !== selSeq) return;
    const s = toPick(p);
    sel.value = s;
    if (s.kind === "ok" || s.kind === "dup") picker?.show({ lat: p.lat, lng: p.lng });
    say(s.kind === "ok" ? `선택한 장소: ${s.pick.name_ko}` : s.kind === "dup" ? T.dup : T.unusable);
  } catch (e) {
    if (my !== selSeq) return;
    console.error("장소 정보 불러오기 실패", e);
    picker?.clearPin();
    if (deadIfQuota(e)) return;
    sel.value = { kind: "fail" };
    say(T.infoFail);
  }
}
async function takeSuggestion(s: PlaceSuggestion) {
  cancelSearch(); // 고른 뒤에 늦게 온 옛 검색 응답이 목록을 다시 열지 않게
  searchMsg.value = "";
  closeList();
  query.value = s.main;
  await takePlace(s.pick);
}
function choose() {
  if (sel.value.kind !== "ok") return; // aria-disabled: 눌러도 아무 일 없다
  emit("choose", sel.value.pick);
  close();
}

onBeforeUnmount(() => { clearTimeout(slowTimer); cancelSearch(); picker?.destroy(); });
defineExpose({ open });
</script>

<template>
  <dialog ref="dlg" class="pick" aria-labelledby="pick-title" data-testid="pick-dialog" @cancel="onCancel" @close="onClose">
   <template v-if="shown">
    <header class="pick-head">
      <h2 id="pick-title" ref="title" tabindex="-1">지도에서 꼭 갈 곳 고르기</h2>
      <button type="button" class="pick-btn" data-testid="pick-close" @click="close">닫기</button>
    </header>
    <div class="pick-search">
      <input ref="input" class="pick-input" type="text" role="combobox" autocomplete="off" :value="query" :disabled="!ready" maxlength="100"
             placeholder="지도에서 장소 찾기" aria-label="지도 장소 검색" aria-autocomplete="list" aria-controls="pick-list"
             :aria-expanded="listOpen" :aria-activedescendant="listOpen && active >= 0 ? `pick-opt-${active}` : undefined" data-testid="pick-input"
             @input="onInput" @compositionstart="composing = true" @compositionend="onCompositionEnd" @keydown="onKey">
      <ul v-if="listOpen && results.length" id="pick-list" class="pick-list" role="listbox" aria-label="장소 제안">
        <li v-for="(r, n) in results" :id="`pick-opt-${n}`" :key="n" class="pick-opt" role="option" :aria-selected="n === active"
            :class="{ cur: n === active }" data-testid="pick-option" @mousedown.prevent @click="takeSuggestion(r)">
          <span class="pick-opt-main" :lang="japaneseLang(r.main)">{{ r.main }}</span><span v-if="r.secondary" class="pick-opt-sub">{{ r.secondary }}</span>
        </li>
      </ul>
      <p v-if="searchMsg" class="pick-msg" data-testid="pick-search-msg">{{ searchMsg }}</p>
    </div>
    <div class="pick-map-wrap">
      <div ref="mapEl" class="pick-map" role="region" aria-label="장소 고르기 지도" data-testid="pick-map" />
      <div v-if="!ready" ref="stateEl" class="pick-state" tabindex="-1" data-testid="pick-state">
        <p>{{ stateText }}</p>
        <button v-if="canRetry" type="button" class="pick-btn" data-testid="pick-retry" @click="retry">다시 시도</button>
      </div>
    </div>
    <div class="pick-bar" data-testid="pick-bar">
      <div class="pick-bar-text">
        <template v-if="sel.kind === 'ok' || sel.kind === 'dup'">
          <span class="pick-bar-k">선택한 장소</span>
          <span class="pick-bar-name" :lang="japaneseLang(sel.pick.name_ko)">{{ sel.pick.name_ko }}</span>
          <span v-if="sel.kind === 'dup'" class="pick-bar-note">{{ T.dup }}</span>
        </template>
        <span v-else-if="sel.kind === 'loading'" class="pick-bar-note">{{ T.barLoading }}</span>
        <span v-else-if="sel.kind === 'fail'" class="pick-bar-note">{{ T.infoFail }}</span>
        <span v-else-if="sel.kind === 'unusable'" class="pick-bar-note">{{ T.unusable }}</span>
        <span v-else class="pick-bar-note">{{ T.hint }}</span>
      </div>
      <button type="button" class="pick-ok" data-testid="pick-select" :aria-disabled="sel.kind === 'ok' ? undefined : 'true'" @click="choose">이 장소 선택</button>
    </div>
    <!-- 창이 열려 있는 동안 뒤쪽 폼의 알림 칸은 읽히지 않아 창 안에 따로 둔다 -->
    <p class="pick-sr" role="status" data-testid="pick-status">{{ announce }}</p>
   </template>
  </dialog>
</template>

<style scoped>
/* 창: 1440은 가운데 창(폭 960·높이 640 이하), 375는 화면 전체. 새 토큰 없음(메인.md 3절 창 모양) */
.pick { padding: 0; border: 0; border-radius: var(--radius-lg); background: var(--color-bg); color: var(--color-ink); box-sizing: border-box;
  width: min(960px, calc(100% - 32px)); max-width: none; height: min(640px, calc(100dvh - 64px)); max-height: none; overflow: hidden; box-shadow: 0 8px 32px var(--color-shadow); }
.pick[open] { display: flex; flex-direction: column; }
.pick::backdrop { background: var(--color-shadow); }
.pick-head { flex: none; display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); min-height: 56px; box-sizing: border-box;
  padding: 0 var(--space-lg); border-bottom: 1px solid var(--color-line); }
.pick-head h2 { margin: 0; font-size: var(--font-size-xl); }
.pick-btn { min-height: var(--size-touch); min-width: var(--size-touch); padding: 0 var(--space-lg); border: 1px solid var(--color-line-input); border-radius: var(--radius-md);
  background: var(--color-bg); font-size: var(--font-size-base); cursor: pointer; }
.pick-btn:hover { background: var(--color-surface); }
.pick-search { flex: none; position: relative; padding: var(--space-sm) var(--space-lg); }
.pick-input { width: 100%; box-sizing: border-box; min-height: var(--size-touch); padding: 0 var(--space-md); border: 1px solid var(--color-line-input);
  border-radius: var(--radius-lg); font-size: var(--font-size-lg); background: var(--color-bg); color: var(--color-ink); }
.pick-input:disabled { background: var(--color-disabled-bg); }
.pick-list { position: absolute; z-index: 2; left: var(--space-lg); right: var(--space-lg); top: calc(var(--size-touch) + var(--space-sm) * 2 - var(--space-xs)); max-height: 40vh; overflow-y: auto;
  list-style: none; margin: 0; padding: 0; background: var(--color-bg); border: 1px solid var(--color-line); border-radius: var(--radius-lg); box-shadow: 0 4px 16px var(--color-shadow); }
.pick-list > * + * { border-top: 1px solid var(--color-line); }
.pick-opt { display: flex; flex-direction: column; min-height: var(--size-touch); box-sizing: border-box; justify-content: center; padding: var(--space-sm) var(--space-md); cursor: pointer; }
.pick-opt:hover, .pick-opt.cur { background: var(--color-surface); }
.pick-opt.cur { outline: 2px solid var(--color-ink); outline-offset: -2px; }
.pick-opt-main { font-size: var(--font-size-base); font-weight: 600; overflow-wrap: anywhere; }
.pick-opt-sub { font-size: var(--font-size-sm); color: var(--color-muted); overflow-wrap: anywhere; }
.pick-msg { margin: var(--space-xs) 0 0; font-size: var(--font-size-md); color: var(--color-muted); overflow-wrap: anywhere; }
/* 지도 칸: 남는 높이 전부(키보드가 올라와도 최소 120px). 구글 로고·약관 글은 가리지 않는다(안쪽 가장자리에 우리 UI를 얹지 않음) */
.pick-map-wrap { flex: 1; min-height: 120px; position: relative; border-top: 1px solid var(--color-line); border-bottom: 1px solid var(--color-line); background: var(--color-map-bg); }
.pick-map { position: absolute; inset: 0; }
.pick-state { position: absolute; inset: 0; z-index: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--space-md);
  padding: var(--space-lg); text-align: center; background: var(--color-map-bg); color: var(--color-ink); font-size: var(--font-size-base); }
.pick-state p { margin: 0; max-width: 32em; }
.pick-state:focus { outline: none; }
/* 아래 바는 지도 밖(로고를 가리지 않음) */
.pick-bar { flex: none; display: flex; align-items: center; justify-content: space-between; gap: var(--space-md); box-sizing: border-box;
  padding: var(--space-md) var(--space-lg) calc(var(--space-md) + env(safe-area-inset-bottom)); }
.pick-bar-text { min-width: 0; display: flex; flex-direction: column; }
.pick-bar-k { font-size: var(--font-size-sm); color: var(--color-muted); }
.pick-bar-name { font-size: var(--font-size-lg); font-weight: 700; overflow-wrap: anywhere; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.pick-bar-note { font-size: var(--font-size-md); color: var(--color-muted); overflow-wrap: anywhere; }
.pick-ok { flex: none; min-height: 48px; padding: 0 var(--space-xl); border: 0; border-radius: var(--radius-lg); background: var(--color-ink); color: var(--color-on-dark);
  font-size: var(--font-size-lg); font-weight: 700; cursor: pointer; }
.pick-ok[aria-disabled="true"] { background: var(--color-disabled-bg); color: var(--color-muted); cursor: default; }
.pick-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; margin: 0; }
@media (max-width: 600px) {
  .pick { width: 100dvw; height: 100dvh; border-radius: 0; padding-top: env(safe-area-inset-top); }
  .pick-bar { flex-direction: column; align-items: stretch; }
  .pick-ok { width: 100%; }
}
</style>
