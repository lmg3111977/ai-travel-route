<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import {
  addSeen, applyReplace, errorNotice, loadSeen, replaceErrorText, replaceRoute, saveSeen, createMapRenderer, defaultTripDate, drawState, fetchCities, initialRouteState, reduceRoute, sameFocus, staticMapUrl, staticOverlay, streamRoute,
  HttpError, StreamEndedError, type CapKind, type City, type ErrorBody, type ErrorCode, type MapRenderer, type RelaxSuggestion,
  type LatLng, type MapFocus, type RouteRequest, LEGAL_DOCS, type LegalPath,
} from "@ai-travel/core";
import ConditionForm from "./ConditionForm.vue";
import WaitingPanel from "./WaitingPanel.vue";
import ResultPanel from "./ResultPanel.vue";
import TurnstileBox from "./TurnstileBox.vue";
import AttributionsPage from "./AttributionsPage.vue";
import LegalPage from "./LegalPage.vue";
import StaticMap from "./StaticMap.vue";

const NAMBA = { lat: 34.6662, lng: 135.5013 };
const START_KO = { namba: "난바", umeda: "우메다" } as const;
const env = import.meta.env;
// 로컬 개발에서 비어 있으면 로컬 백엔드를 쓴다. 배포 빌드는 .env 값이 꼭 있어야 한다.
const apiBase = env.VITE_API_BASE_URL || (env.DEV ? "http://localhost:8000" : "");
// 비면 위젯 없이 보낸다(로컬 백엔드는 TURNSTILE_SECRET이 비면 검사를 건너뜀). 배포 빌드는 꼭 넣는다.
const siteKey = env.VITE_TURNSTILE_SITE_KEY || "";
// 라우터 없이 경로만 나눈다(Workers not_found_handling=single-page-application이 /attributions·/privacy·/terms도 index.html로 보냄)
const path = location.pathname.replace(/\/+$/, "");
const legalPath = Object.hasOwn(LEGAL_DOCS, path) ? (path as LegalPath) : null;
const isTextPage = path === "/attributions" || !!legalPath; // 글만 있는 화면(출처·방침·약관): 지도·도시 목록을 안 씀

const mapEl = ref<HTMLElement>();
const mapNote = ref("");
const cities = ref<City[]>([]);
const loadError = ref("");
const screen = ref<"form" | "waiting">("form");
const state = ref(initialRouteState());
const connError = ref("");
type Refusal = { code: ErrorCode; hint: string; cap?: CapKind | null };
const refusal = ref<Refusal | null>(null); // 스트림 열기 전 거절(403·422·429)
const token = ref<string | null>(null);
const busy = ref(false);
const form = ref<Required<Omit<RouteRequest, "seed" | "turnstile_token" | "exclude_ids">>>({
  city: "osaka", trip_date: defaultTripDate(), duration: "full", start_time: "10:00", start_point: "namba",
  budget: "mid", companion: "solo", themes: ["sight", "food"], lesser_known: "mid", note: "",
});
// R2a: 이미 본 장소 id(이 탭의 sessionStorage에만, 서버에 사용자별로 남기지 않음 D-018)
const sessionStore = (() => { try { return window.sessionStorage; } catch { return undefined; } })();
const seen = ref<string[]>(loadSeen(sessionStore));
const lastExcluded = ref(0); // 지금 화면 결과를 낸 요청이 뺀 본 장소 수(후보 부족 안내에서 초기화 버튼을 보일지)
const replacing = ref<string | null>(null); // R2b: 바꾸는 중인 장소 id
const changedId = ref<string | null>(null); // 마지막으로 바꿔 넣은 장소(결과 화면에 "변경함" 표시)
const replaceError = ref("");
// 결과·오류 화면에서 [다시 추천]을 누를 때 쓸 새 Turnstile 토큰(토큰은 한 번만 쓸 수 있다)
// 대기 중 멈춤(연결 끊김·서버 시간 초과·서버 오류, 스트림 전 거절 포함): 받은 장소는 남기고 [다시 시도]를 보인다(시안 v2 8번)
const halted = computed(() => {
  const err = refusal.value ?? state.value.error;
  return screen.value === "waiting" && !busy.value && (!!connError.value || (!!err && errorNotice(err.code).kind === "retry"));
});
const canAgain = computed(() => screen.value === "waiting" && !busy.value
  && (state.value.phase === "done" || state.value.error?.code === "NOT_ENOUGH_CANDIDATES" || halted.value));
let renderer: MapRenderer | undefined;
let authFailed = false;
let mapLoading: Promise<void> | undefined; // Maps JS는 [상세 지도 보기]를 처음 누를 때 한 번만 불러온다(D-044 ③)
const lastStart = ref<LatLng | null>(null); // 지금 보여 주는 결과의 출발 좌표
// D-044: 지도 영역은 결과 화면에만. 기본은 정적 이미지, [상세 지도 보기] 뒤에만 라이브 지도
const showMap = computed(() => !isTextPage && screen.value === "waiting" && state.value.phase === "done");
const liveMap = ref(false);
const staticFailed = ref(false);
// 결과 화면에서만 만든다: 숨은 지도 칸의 <img>도 브라우저가 받아 와서, 대기 중 장소마다 이미지 요청이 생긴다
const staticSrc = computed(() => showMap.value && env.VITE_GOOGLE_MAPS_BROWSER_KEY && lastStart.value
  ? staticMapUrl(state.value, lastStart.value, { key: env.VITE_GOOGLE_MAPS_BROWSER_KEY }) : "");
const overlay = computed(() => (staticSrc.value && lastStart.value ? staticOverlay(state.value, lastStart.value) : { lines: [], pins: [] }));
// 결과 카드를 누르면 지도에서 강조(이동 카드 = 그 선만 진하게·확대, 장소 카드 = 그 위치로). 같은 카드·지도 밖을 누르면 해제
const focus = ref<MapFocus | null>(null);
const liveMoved = ref(false); // 라이브 지도가 전체 보기에서 벗어났는지(위치 초기화 버튼)
function pick(f: MapFocus) { focus.value = sameFocus(focus.value, f) ? null : f; }
function onLayoutClick(e: MouseEvent) {
  const t = e.target as Element;
  if (focus.value && !t.closest(".map-wrap, [data-focus]")) focus.value = null;
}
watch(focus, (f) => { if (liveMap.value) renderer?.focus(f); });

async function loadMap() {
  if (!env.VITE_GOOGLE_MAPS_BROWSER_KEY || !env.VITE_GOOGLE_MAP_ID) {
    mapNote.value = "지도 키가 없어 상세 지도를 볼 수 없습니다(web-vue/.env).";
    return;
  }
  mapNote.value = "지도를 불러오는 중…";
  try {
    renderer = await createMapRenderer(mapEl.value!, {
      apiKey: env.VITE_GOOGLE_MAPS_BROWSER_KEY, mapId: env.VITE_GOOGLE_MAP_ID, center: NAMBA,
      onMoved: (m) => { liveMoved.value = m; },
      // 로드가 끝난 뒤에 와도 정적 지도로 돌아가게 liveMap도 끈다
      onAuthFailure: () => { authFailed = true; renderer = undefined; liveMap.value = false; mapNote.value = "구글 지도 인증 실패(키·허용 주소 확인)"; },
    });
    if (authFailed) renderer = undefined; // 로드 중에 인증 실패가 먼저 온 경우
    else mapNote.value = "";
  } catch (e) {
    mapNote.value = `상세 지도를 불러오지 못했습니다(새로고침 후 다시 시도): ${(e as Error).message}`;
  }
}

/** 라이브 지도에 지금 결과를 처음부터 다시 그린다(열 때·바꾸기 뒤). */
function redrawLive() {
  if (!liveMap.value || !renderer || !lastStart.value) return;
  try {
    drawState(renderer, state.value, lastStart.value);
    if (focus.value) renderer.focus(focus.value);
    mapNote.value = "";
  } catch (err) {
    mapNote.value = `지도에 표시하지 못했습니다: ${(err as Error).message}`;
  }
}

async function openLiveMap() {
  liveMap.value = true;
  await nextTick(); // 지도 칸이 보인 뒤에 그려야 fitBounds가 맞는다
  mapLoading ??= loadMap();
  await mapLoading;
  if (!renderer) liveMap.value = false; // 불러오기 실패면 정적 지도로 돌아가고 안내 문구를 남긴다
  redrawLive();
}

onMounted(async () => {
  if (isTextPage) return;
  if (!apiBase) {
    loadError.value = "VITE_API_BASE_URL이 비어 있습니다(web-vue/.env 확인).";
    return;
  }
  if (!siteKey && !env.DEV) loadError.value = "VITE_TURNSTILE_SITE_KEY가 비어 있어 요청이 거절됩니다(배포 빌드 확인).";
  try {
    cities.value = await fetchCities(apiBase);
  } catch (e) {
    loadError.value = `도시 목록을 불러오지 못해 추천을 시작할 수 없습니다. 새로고침해 주세요(${(e as Error).message}).`;
  }
});

function refusalOf(e: HttpError): Refusal | null {
  try {
    const body = JSON.parse(e.body) as ErrorBody;
    if (body.type === "error") return { code: body.code, hint: body.hint, cap: body.cap };
  } catch { /* JSON이 아니면 상태 코드만 */ }
  return null;
}

function applyRelax(patch: RelaxSuggestion["patch"]) {
  form.value = { ...form.value, ...patch };
  screen.value = "form";
}

function remember(ids: string[]) {
  seen.value = addSeen(seen.value, ids);
  saveSeen(sessionStore, seen.value);
}

function resetSeen() {
  seen.value = [];
  saveSeen(sessionStore, []);
}

/** 같은 조건으로 다시 추천: 지금까지 본 장소를 빼고 보낸다. 새 seed는 서버가 만든다. */
function again(reset = false) {
  if (reset) resetSeen();
  run([...seen.value]);
}

async function replacePlace(id: string) {
  const recId = state.value.recId;
  if (!recId || replacing.value) return;
  replacing.value = id;
  replaceError.value = "";
  try {
    const res = await replaceRoute(apiBase, {
      rec_id: recId, replace_id: id, kept_ids: state.value.places.map((p) => p.id), exclude_ids: [...seen.value],
    });
    if (state.value.recId !== recId) return; // 그사이 새 추천을 받았으면 옛 응답은 버린다
    focus.value = null; // 루트가 바뀌면 강조를 푼다
    state.value = applyReplace(state.value, res);
    changedId.value = res.place.id;
    remember([res.place.id]);
    staticFailed.value = false; // 새 주소로 정적 이미지를 다시 받아 본다
    redrawLive(); // 정적 지도는 staticSrc가 상태에서 다시 만든다
  } catch (e) {
    if (!(e instanceof HttpError)) console.error("바꾸기 실패", e); // 화면 쪽 오류가 같은 안내 문구에 묻히지 않게
    if (state.value.recId === recId) replaceError.value = replaceErrorText(e);
  } finally {
    replacing.value = null;
  }
}

async function run(excludeIds: string[] = []) {
  const turnstileToken = token.value; // 조건 화면이 사라지면 위젯이 토큰을 지운다
  busy.value = true;
  screen.value = "waiting";
  state.value = initialRouteState();
  connError.value = "";
  refusal.value = null;
  replaceError.value = "";
  changedId.value = null;
  lastExcluded.value = excludeIds.length;
  focus.value = null;
  liveMoved.value = false;
  liveMap.value = false; // 새 추천은 늘 정적 지도로 시작하고, 대기 중에는 라이브 지도에 그리지 않는다
  staticFailed.value = false;
  renderer?.clear();
  const req = { ...form.value, themes: [...form.value.themes], turnstile_token: turnstileToken, exclude_ids: excludeIds };
  const start = cities.value.find((c) => c.code === req.city)?.start_points[req.start_point] ?? NAMBA;
  lastStart.value = start;
  try {
    await streamRoute(apiBase, req, (e) => {
      state.value = reduceRoute(state.value, e);
    });
  } catch (e) {
    refusal.value = e instanceof HttpError ? refusalOf(e) : null;
    connError.value = e instanceof HttpError ? (refusal.value ? "" : `서버 응답 ${e.status}`)
      : e instanceof StreamEndedError ? "연결이 중간에 끊겼습니다."
      : `연결 실패: ${(e as Error).message}`;
  } finally {
    busy.value = false;
    if (state.value.phase === "done") remember(state.value.places.map((p) => p.id));
  }
}
</script>

<template>
  <main class="layout" @click="onLayoutClick">
    <section class="panel" :class="{ wide: isTextPage, solo: !isTextPage && !showMap }">
      <h1><a href="/" class="home">AI 여행 루트</a></h1>
      <LegalPage v-if="legalPath" :path="legalPath" />
      <AttributionsPage v-else-if="isTextPage" />
      <template v-else>
        <p v-if="loadError" class="band" role="alert">{{ loadError }}</p>
        <template v-if="screen === 'form'">
          <ConditionForm v-model="form" :cities="cities" :disabled="busy || !apiBase || !cities.length || (!!siteKey && !token)"
                         @submit="run()" />
          <TurnstileBox v-if="siteKey" v-model="token" :site-key="siteKey" />
        </template>
        <ResultPanel v-else-if="state.phase === 'done'" :state="state" :start-time="form.start_time"
                     :start-label="START_KO[form.start_point]" :replacing="replacing" :changed-id="changedId" :replace-error="replaceError"
                     :seen-count="seen.length" :focus="focus" @focus="pick" :again-disabled="busy || !!replacing || (!!siteKey && !token)"
                     @back="screen = 'form'" @again="again()" @reset-seen="resetSeen" @replace="replacePlace" />
        <WaitingPanel v-else :state="state" :conn-error="connError" :refusal="refusal" :form="form"
                      :excluded="lastExcluded" :again-disabled="busy || (!!siteKey && !token)" :halted="halted"
                      @back="screen = 'form'" @relax="applyRelax" @reset-again="again(true)" @retry="again()" />
        <TurnstileBox v-if="siteKey && canAgain" v-model="token" :site-key="siteKey" />
      </template>
      <footer class="footer"><a href="/attributions" data-testid="attributions-link">출처·라이선스</a> ·
        <a href="/privacy" data-testid="privacy-link"><strong>개인정보처리방침</strong></a> ·
        <a href="/terms" data-testid="terms-link">이용약관</a></footer>
    </section>
    <div v-show="showMap" class="map-wrap" data-testid="map-area">
      <StaticMap v-if="!liveMap && staticSrc && !staticFailed" :src="staticSrc"
                 :overlay="overlay" :focus="focus" alt="루트 지도: 출발 표시와 방문 순서대로 번호 핀" @error="staticFailed = true" />
      <div v-show="liveMap" ref="mapEl" class="map" />
      <button v-if="!liveMap" type="button" class="map-btn live-btn" :class="{ alone: !staticSrc || staticFailed }"
              data-testid="live-map" @click="openLiveMap">상세 지도 보기</button>
      <button v-if="liveMap && liveMoved" type="button" class="map-btn zoom-reset live" data-testid="live-reset"
              @click="renderer?.resetView()">위치 초기화</button>
      <p v-if="mapNote" class="map-note" data-testid="map-note">{{ mapNote }}</p>
    </div>
  </main>
</template>

<style>
/* 값은 모두 tokens.css(원본 core design-tokens.ts)의 변수. 배치: 데스크톱은 지도 왼쪽·시간표 오른쪽 400px(시안 v2 12번). */
html, body, #app { margin: 0; height: 100%; font-family: var(--font-family); color: var(--color-ink); background: var(--color-bg); line-height: 1.5; }
a { color: var(--color-route); }
:focus-visible { outline: 3px solid var(--color-ink); outline-offset: 2px; } /* 선택 표시(파랑)와 구분되는 검정 포커스 고리 */
.num, .tm, .time { font-variant-numeric: tabular-nums; }
.layout { display: flex; height: 100%; }
.panel { width: var(--size-panel); flex: none; padding: var(--space-lg) var(--space-xl) var(--space-xxl); box-sizing: border-box; overflow-y: auto; border-left: 1px solid var(--color-line); }
.panel h1 { font-size: var(--font-size-xl); margin: 0 0 var(--space-md); }
.home { color: inherit; text-decoration: none; }

/* 조건 화면(모양은 메인페이지 조각 D-054·D-055에서 바뀜, 여기서는 값만 토큰) */
.conditions { display: flex; flex-direction: column; gap: var(--space-md); }
.conditions label { display: flex; flex-direction: column; gap: var(--space-xs); font-size: var(--font-size-sm); color: var(--color-muted); }
.conditions fieldset { border: 0; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: var(--space-sm); }
.conditions legend { font-size: var(--font-size-sm); color: var(--color-muted); margin-bottom: var(--space-xs); padding: 0; }
.conditions input, .conditions select { padding: var(--space-sm); font-size: var(--font-size-md); }
.chip { padding: var(--space-xs) var(--space-md); border: 1px solid var(--color-line-strong); border-radius: var(--radius-pill); background: var(--color-bg); color: var(--color-ink); cursor: pointer; font: inherit; font-size: var(--font-size-sm); }
.chip.on { background: var(--color-route); border-color: var(--color-route); color: var(--color-on-dark); }
.primary { padding: var(--space-md); font: inherit; font-size: var(--font-size-base); font-weight: 700; background: var(--color-route); color: var(--color-on-dark); border: 0; border-radius: var(--radius-md); cursor: pointer; }
.primary:disabled { background: var(--color-disabled-bg); color: var(--color-muted); cursor: default; }
.turnstile { margin-top: var(--space-md); min-height: 65px; }

/* 버튼 묶음(D-048 ⑪ GOV.UK): 주 버튼 진한 색, 보조 버튼 회색. 누르면 1px 내려감, 비활성은 회색 글자 */
.btns { display: flex; gap: var(--space-sm); margin-top: var(--space-lg); flex-wrap: wrap; }
.btn1, .btn2 { min-height: var(--size-touch); padding: 0 var(--space-lg); border-radius: var(--radius-md); font: inherit; font-size: var(--font-size-md); cursor: pointer; }
.btn1 { background: var(--color-ink); color: var(--color-on-dark); border: 1px solid var(--color-ink); font-weight: 700; }
.btn1:hover:not(:disabled) { background: var(--color-route-ink); border-color: var(--color-route-ink); }
.btn2 { background: var(--color-surface); color: var(--color-ink); border: 1px solid var(--color-line); }
.btn2:hover:not(:disabled) { background: var(--color-disabled-bg); border-color: var(--color-line-strong); }
.btn1:active:not(:disabled), .btn2:active:not(:disabled) { transform: translateY(1px); }
.btn1:disabled, .btn2:disabled { background: var(--color-disabled-bg); color: var(--color-muted); border-color: var(--color-disabled-bg); cursor: default; }
.btns.block { flex-direction: column; }
.linklike { border: 0; background: none; padding: 0; color: var(--color-route); cursor: pointer; font: inherit; text-decoration: underline; }
.note { font-size: var(--font-size-xs); color: var(--color-muted); margin: var(--space-sm) 0 0; }
.status { color: var(--color-muted); }
.status.error { color: var(--color-err); font-weight: 600; }

/* 결과 화면 머리 */
.route-head { font-size: var(--font-size-lg); font-weight: 700; margin: 0 0 var(--space-md); }

/* 세로 타임라인(D-048 ⑦⑧ NAVITIME·Citymapper): 시각 칸 · 노선 칸(정거장 원·선) · 내용 */
.tl { list-style: none; margin: 0; padding: 0; }
.tl .stop, .tl .leg { display: grid; grid-template-columns: var(--size-time-col) var(--size-rail) 1fr; gap: 0 var(--space-sm); padding: 0 var(--space-xs); border-radius: var(--radius-md); }
.tl .tm { font-weight: 700; font-size: var(--font-size-md); text-align: right; padding-top: var(--space-xxs); }
.tl .tm small { display: block; font-weight: 400; color: var(--color-muted); font-size: var(--font-size-xs); }
.rail { position: relative; display: flex; justify-content: center; align-self: stretch; }
.stop .rail::after { content: ""; position: absolute; top: var(--size-rail); bottom: 0; left: 50%; width: var(--size-line); margin-left: calc(var(--size-line) / -2); background: var(--color-route); }
.stop .rail.est::after { background: repeating-linear-gradient(var(--color-est) 0 6px, transparent 6px 11px); }
.stop .rail.end::after { display: none; }
.stopno { position: relative; z-index: 1; box-sizing: border-box; width: var(--size-rail); height: var(--size-rail); border-radius: 50%; background: var(--color-bg); border: 3px solid var(--color-route); color: var(--color-route); font-weight: 800; font-size: var(--font-size-sm); display: flex; align-items: center; justify-content: center; }
.stopno.startno { border-radius: var(--radius-sm); width: auto; padding: 0 var(--space-xxs); white-space: nowrap; background: var(--color-ink); border-color: var(--color-ink); color: var(--color-on-dark); font-size: var(--font-size-xs); }
.stop .body { padding-bottom: var(--space-md); min-width: 0; }
.pname { font-weight: 700; font-size: var(--font-size-lg); line-height: 1.3; }
.pname small { font-weight: 400; color: var(--color-muted); font-size: var(--font-size-xs); margin-left: var(--space-xs); }
.leg { min-height: var(--size-touch); }
.leg .line { justify-self: center; width: var(--size-line); background: var(--color-route); }
.leg.est .line { background: repeating-linear-gradient(var(--color-est) 0 6px, transparent 6px 11px); }
.leg .what { font-size: var(--font-size-sm); color: var(--color-muted); align-self: center; display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--space-sm); }
.leg.est .what { color: var(--color-est-text); }
.meta { font-size: var(--font-size-xs); color: var(--color-muted); margin-top: var(--space-xxs); }
.intro { margin: var(--space-xs) 0 0; font-size: var(--font-size-md); color: var(--color-muted); }
.src { font-size: var(--font-size-xs); color: var(--color-muted); }
.acts { display: flex; flex-wrap: wrap; gap: 0 var(--space-md); margin-top: var(--space-xs); }
.act { display: inline-flex; align-items: center; padding: var(--space-xxs) 0; border: 0; background: none; font: inherit; font-size: var(--font-size-sm); color: var(--color-route); text-decoration: underline; cursor: pointer; }
.act:disabled { color: var(--color-muted); cursor: default; }
/* 카드 상태(D-052 넘겨받음): 호버 = 회색 바탕, 선택 = 파란 테두리 + 정거장 원 채움·선 굵게, 바꾼 곳 = 옅은 파랑 바탕 */
[data-focus] { cursor: pointer; }
.tl [data-focus]:hover { background: var(--color-surface); }
.tl .changed, .tl .changed:hover { background: var(--color-route-soft); }
.tl .selected { box-shadow: inset 0 0 0 2px var(--color-route); }
.stop.selected .stopno { background: var(--color-route); color: var(--color-on-dark); }
.leg.selected .line { width: calc(var(--size-line) * 2); }

/* 태그(D-048 ⑨ GOV.UK): 테마 스티커 3쌍(D-003)·경고·변경함 */
.tags { display: flex; flex-wrap: wrap; gap: var(--space-xs); margin-top: var(--space-xs); }
.tag { display: inline-block; font-size: var(--font-size-xs); font-weight: 700; padding: 0 var(--space-sm); border-radius: var(--radius-sm); line-height: 1.6; }
.t-sight { background: var(--color-sight-bg); color: var(--color-sight); }
.t-food { background: var(--color-food-bg); color: var(--color-food); }
.t-cafe { background: var(--color-cafe-bg); color: var(--color-cafe); }
.t-warn { background: var(--color-warn-bg); color: var(--color-warn); }
.t-note { background: var(--color-surface); color: var(--color-ink); box-shadow: inset 0 0 0 1px var(--color-line); }
.t-new { background: var(--color-route); color: var(--color-on-dark); }
.t-est { background: var(--color-bg); color: var(--color-est-text); box-shadow: inset 0 0 0 1px var(--color-est); }

/* 안내 상자(D-048 ⑭ GOV.UK Notification banner): 색 띠 제목 + 흰 본문. 안내 파랑, 한도·확인 실패 노랑 */
.notice { border: 4px solid var(--color-route); border-radius: var(--radius-sm); margin: 0 0 var(--space-md); background: var(--color-bg); }
.notice-head { margin: 0; background: var(--color-route); color: var(--color-on-dark); font-size: var(--font-size-sm); font-weight: 700; padding: var(--space-xxs) var(--space-md); }
.notice-body { padding: var(--space-md); }
.notice-title { margin: 0 0 var(--space-xs); font-weight: 700; font-size: var(--font-size-lg); }
.notice-detail { margin: 0; font-size: var(--font-size-md); }
.notice.warn { border-color: var(--color-warn-band); }
.notice.warn .notice-head { background: var(--color-warn-band); }
.relax { display: flex; flex-direction: column; gap: var(--space-sm); margin-top: var(--space-md); }
.relax-btn { display: flex; justify-content: space-between; align-items: center; gap: var(--space-sm); min-height: var(--size-touch); padding: 0 var(--space-md); border: 1px solid var(--color-line); border-radius: var(--radius-md); background: var(--color-bg); color: var(--color-ink); font: inherit; font-size: var(--font-size-md); text-align: left; cursor: pointer; }
.relax-btn b { color: var(--color-route); font-size: var(--font-size-sm); white-space: nowrap; }
.relax-btn:hover { background: var(--color-surface); }
/* 오류 요약(D-048 ⑮ GOV.UK Error summary)·오류 띠 */
.errsum { border: 4px solid var(--color-err); padding: var(--space-md); margin: 0 0 var(--space-lg); }
.errsum .notice-title { color: var(--color-ink); }
.band { background: var(--color-err); color: var(--color-on-dark); font-size: var(--font-size-md); font-weight: 600; padding: var(--space-sm) var(--space-lg); margin: 0 0 var(--space-md); border-radius: var(--radius-sm); }

/* 대기 화면: 단계 진행(D-048 ⑤ Carbon) + 하나씩 도착하는 목록(⑥ 순서 번호 + 회색 자리 표시) */
.steps { display: flex; gap: var(--space-sm); list-style: none; margin: var(--space-xs) 0 var(--space-lg); padding: 0; }
.step { flex: 1; border-top: 3px solid var(--color-line); padding-top: var(--space-xs); font-size: var(--font-size-xs); line-height: 1.35; color: var(--color-muted); display: flex; gap: var(--space-xs); align-items: flex-start; }
.step.done { border-color: var(--color-ink); color: var(--color-ink); }
.step.now { border-color: var(--color-route); color: var(--color-route); font-weight: 700; }
.step.halt { border-color: var(--color-err); color: var(--color-err); font-weight: 700; }
.dot { margin-top: var(--space-xxs); width: var(--space-md); height: var(--space-md); border-radius: 50%; border: 2px solid currentColor; box-sizing: border-box; flex: none; }
.step.done .dot { background: currentColor; }
.step.now .dot { background: linear-gradient(90deg, currentColor 50%, transparent 50%); }
.arr { list-style: none; margin: 0; padding: 0; }
.arr li { display: flex; gap: var(--space-sm); align-items: flex-start; padding: var(--space-sm) 0; border-bottom: 1px solid var(--color-line); animation: arrive .25s ease-out; }
.arr .badge { width: 26px; height: 26px; border-radius: 50%; background: var(--color-route); color: var(--color-on-dark); font-weight: 700; font-size: var(--font-size-sm); display: flex; align-items: center; justify-content: center; flex: none; }
.arr li.wait .badge { background: var(--color-disabled-bg); color: transparent; }
.arr .sk { display: block; height: var(--space-md); margin-top: var(--space-sm); border-radius: var(--radius-sm); background: var(--color-disabled-bg); }
.arr .grow { flex: 1; min-width: 0; }
@keyframes arrive { from { opacity: 0; transform: translateY(4px); } }
.removed { margin: var(--space-xs) 0 0; padding-left: var(--space-lg); font-size: var(--font-size-md); }

/* 출처 페이지(시안 v2 1번) */
.attributions { font-size: var(--font-size-md); line-height: 1.6; }
.attributions h2 { font-size: var(--font-size-xl); margin: 0 0 var(--space-sm); }
.attributions h3 { font-size: var(--font-size-lg); margin: var(--space-xl) 0 var(--space-xs); }
.attributions ul { padding-left: var(--space-lg); margin: var(--space-xs) 0; }
.back { display: inline-flex; align-items: center; min-height: var(--size-touch); font-size: var(--font-size-md); }
.notice-txt { background: var(--color-surface); padding: var(--space-sm) var(--space-md); border-radius: var(--radius-md); font-size: var(--font-size-xs); }
.notice-txt p { margin: var(--space-xxs) 0; }
.sources { font-size: var(--font-size-xs); color: var(--color-muted); line-height: 1.5; margin-top: var(--space-lg); }
.footer { margin-top: var(--space-lg); font-size: var(--font-size-xs); }
/* 방침·약관(L5): 출처 페이지 모양 + 표. 표는 좁은 화면에서 표 안에서만 가로로 밀린다. */
.table-wrap { overflow-x: auto; margin: var(--space-xs) 0; }
.legal table { border-collapse: collapse; font-size: var(--font-size-sm); line-height: 1.5; min-width: 100%; }
.legal th, .legal td { border: 1px solid var(--color-line); padding: var(--space-xxs) var(--space-xs); text-align: left; vertical-align: top; min-width: 6em; }
.legal th { background: var(--color-surface); white-space: nowrap; }
.panel.wide { width: 100%; max-width: 760px; margin: 0 auto; border: 0; }
.panel.solo { width: 100%; max-width: 480px; margin: 0 auto; border: 0; }

/* 지도 칸(D-044·D-049·D-052): 정적 이미지 + SVG 핀·선, 라이브 지도는 [상세 지도 보기] 뒤 */
.map-wrap { flex: 1; position: relative; order: -1; background: var(--color-map-bg); }
.map { position: absolute; inset: 0; }
.static-map { position: absolute; inset: 0; overflow: hidden; background: var(--color-map-bg); touch-action: none; cursor: grab; user-select: none; }
.static-map:active { cursor: grabbing; }
.static-layer { position: absolute; inset: 0; transform-origin: 0 0; }
.static-layer.anim { transition: transform .3s ease; }
.static-layer img, .static-layer svg { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; pointer-events: none; }
.static-layer text { font-family: var(--font-family); }
.map-btn { min-height: var(--size-touch); padding: 0 var(--space-md); border: 1px solid var(--color-line); border-radius: var(--radius-md); background: var(--color-bg); color: var(--color-ink); font: inherit; font-size: var(--font-size-md); box-shadow: 0 1px 4px var(--color-shadow); cursor: pointer; }
.map-btn:hover { background: var(--color-surface); }
.zoom-ctl { position: absolute; left: var(--space-md); bottom: var(--space-xxl); display: flex; flex-direction: column; box-shadow: 0 1px 4px var(--color-shadow); border-radius: var(--radius-md); overflow: hidden; }
.zoom-ctl button { width: var(--size-touch); height: var(--size-touch); border: 0; background: var(--color-bg); color: var(--color-ink); font-size: var(--font-size-xl); cursor: pointer; }
.zoom-ctl button:hover { background: var(--color-surface); }
.zoom-ctl button + button { border-top: 1px solid var(--color-line); }
.zoom-reset { position: absolute; right: var(--space-md); top: var(--space-md); }
.zoom-reset.live { right: auto; left: 50%; transform: translateX(-50%); }
.live-btn { position: absolute; right: var(--space-md); bottom: var(--space-xxl); }
.live-btn.alone { right: 50%; bottom: 50%; transform: translate(50%, 50%); }
.map-note { position: absolute; top: var(--space-md); left: var(--space-md); margin: 0; padding: var(--space-xs) var(--space-md); background: var(--color-scrim); border-radius: var(--radius-sm); font-size: var(--font-size-sm); }

/* 터치 기기: 글 속 링크·작은 버튼도 누르는 영역 44px */
@media (pointer: coarse) {
  .act, .leg .what a, .linklike { display: inline-flex; align-items: center; min-height: var(--size-touch); }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
/* 좁은 화면: 지도 위(45%), 시간표 아래 */
@media (max-width: 640px) {
  .layout { flex-direction: column; }
  .map-wrap { flex: none; height: 45%; }
  .panel { width: 100%; flex: 1; min-height: 0; padding: var(--space-lg); border-left: 0; border-top: 1px solid var(--color-line); }
  .panel.solo { border-top: 0; }
}
</style>
