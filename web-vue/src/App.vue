<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import {
  addSeen, applyReplace, loadSeen, replaceErrorText, replaceRoute, saveSeen, createMapRenderer, defaultTripDate, drawState, fetchCities, initialRouteState, reduceRoute, sameFocus, staticMapUrl, staticOverlay, streamRoute,
  HttpError, StreamEndedError, type CapKind, type City, type ErrorBody, type ErrorCode, type MapRenderer, type RelaxSuggestion,
  type LatLng, type MapFocus, type RouteRequest,
} from "@ai-travel/core";
import ConditionForm from "./ConditionForm.vue";
import WaitingPanel from "./WaitingPanel.vue";
import ResultPanel from "./ResultPanel.vue";
import TurnstileBox from "./TurnstileBox.vue";
import AttributionsPage from "./AttributionsPage.vue";
import StaticMap from "./StaticMap.vue";

const NAMBA = { lat: 34.6662, lng: 135.5013 };
const START_KO = { namba: "난바", umeda: "우메다" } as const;
const env = import.meta.env;
// 로컬 개발에서 비어 있으면 로컬 백엔드를 쓴다. 배포 빌드는 .env 값이 꼭 있어야 한다.
const apiBase = env.VITE_API_BASE_URL || (env.DEV ? "http://localhost:8000" : "");
// 비면 위젯 없이 보낸다(로컬 백엔드는 TURNSTILE_SECRET이 비면 검사를 건너뜀). 배포 빌드는 꼭 넣는다.
const siteKey = env.VITE_TURNSTILE_SITE_KEY || "";
// 라우터 없이 경로 하나만 나눈다(Workers not_found_handling=single-page-application이 /attributions도 index.html로 보냄)
const isAttributions = location.pathname.replace(/\/+$/, "") === "/attributions";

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
const replaceError = ref("");
// 결과·오류 화면에서 [다시 추천]을 누를 때 쓸 새 Turnstile 토큰(토큰은 한 번만 쓸 수 있다)
const canAgain = computed(() => screen.value === "waiting" && !busy.value
  && (state.value.phase === "done" || state.value.error?.code === "NOT_ENOUGH_CANDIDATES"));
let renderer: MapRenderer | undefined;
let authFailed = false;
let mapLoading: Promise<void> | undefined; // Maps JS는 [상세 지도 보기]를 처음 누를 때 한 번만 불러온다(D-044 ③)
const lastStart = ref<LatLng | null>(null); // 지금 보여 주는 결과의 출발 좌표
// D-044: 지도 영역은 결과 화면에만. 기본은 정적 이미지, [상세 지도 보기] 뒤에만 라이브 지도
const showMap = computed(() => !isAttributions && screen.value === "waiting" && state.value.phase === "done");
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
      onAuthFailure: () => { authFailed = true; renderer = undefined; mapNote.value = "구글 지도 인증 실패(키·허용 주소 확인)"; },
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
  if (isAttributions) return;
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
      : e instanceof StreamEndedError ? "연결이 중간에 끊겼습니다. 다시 시도해 주세요."
      : `연결 실패: ${(e as Error).message}`;
  } finally {
    busy.value = false;
    if (state.value.phase === "done") remember(state.value.places.map((p) => p.id));
  }
}
</script>

<template>
  <main class="layout" @click="onLayoutClick">
    <section class="panel" :class="{ wide: isAttributions, solo: !isAttributions && !showMap }">
      <h1><a href="/" class="home">AI 여행 루트</a></h1>
      <AttributionsPage v-if="isAttributions" />
      <template v-else>
        <p v-if="loadError" class="status error">{{ loadError }}</p>
        <template v-if="screen === 'form'">
          <ConditionForm v-model="form" :cities="cities" :disabled="busy || !apiBase || !cities.length || (!!siteKey && !token)"
                         @submit="run()" />
          <TurnstileBox v-if="siteKey" v-model="token" :site-key="siteKey" />
        </template>
        <ResultPanel v-else-if="state.phase === 'done'" :state="state" :start-time="form.start_time"
                     :start-label="START_KO[form.start_point]" :replacing="replacing" :replace-error="replaceError"
                     :seen-count="seen.length" :focus="focus" @focus="pick" :again-disabled="busy || !!replacing || (!!siteKey && !token)"
                     @back="screen = 'form'" @again="again()" @reset-seen="resetSeen" @replace="replacePlace" />
        <WaitingPanel v-else :state="state" :conn-error="connError" :refusal="refusal" :form="form"
                      :excluded="lastExcluded" :again-disabled="busy || (!!siteKey && !token)"
                      @back="screen = 'form'" @relax="applyRelax" @reset-again="again(true)" />
        <TurnstileBox v-if="siteKey && canAgain" v-model="token" :site-key="siteKey" />
      </template>
      <footer class="footer"><a href="/attributions" data-testid="attributions-link">출처·라이선스</a></footer>
    </section>
    <div v-show="showMap" class="map-wrap" data-testid="map-area">
      <StaticMap v-if="!liveMap && staticSrc && !staticFailed" :src="staticSrc"
                 :overlay="overlay" :focus="focus" alt="루트 지도: 출발 S, 방문 순서대로 번호 핀" @error="staticFailed = true" />
      <div v-show="liveMap" ref="mapEl" class="map" />
      <button v-if="!liveMap" type="button" class="primary live-btn" :class="{ alone: !staticSrc || staticFailed }"
              data-testid="live-map" @click="openLiveMap">상세 지도 보기</button>
      <button v-if="liveMap && liveMoved" type="button" class="zoom-reset live" data-testid="live-reset"
              @click="renderer?.resetView()">위치 초기화</button>
      <p v-if="mapNote" class="map-note" data-testid="map-note">{{ mapNote }}</p>
    </div>
  </main>
</template>

<style>
html, body, #app { margin: 0; height: 100%; font-family: system-ui, sans-serif; }
.layout { display: flex; height: 100%; }
.panel { width: 340px; padding: 16px; box-sizing: border-box; overflow-y: auto; }
.panel h1 { font-size: 18px; margin: 0 0 12px; }
.conditions { display: flex; flex-direction: column; gap: 12px; }
.conditions label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #444; }
.conditions fieldset { border: 0; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.conditions legend { font-size: 13px; color: #444; margin-bottom: 4px; padding: 0; }
.conditions input, .conditions select { padding: 6px; font-size: 14px; }
.chip { padding: 5px 12px; border: 1px solid #bbb; border-radius: 999px; background: #fff; cursor: pointer; font-size: 13px; }
.chip.on { background: #1a73e8; border-color: #1a73e8; color: #fff; }
.primary { padding: 10px; font-size: 15px; background: #1a73e8; color: #fff; border: 0; border-radius: 6px; cursor: pointer; }
.primary:disabled { background: #9bb8e8; cursor: default; }
.stages { list-style: none; padding: 0; margin: 0 0 12px; font-size: 13px; color: #999; }
.stages li::before { content: "○ "; }
.stages li.done { color: #1a7f37; }
.stages li.done::before { content: "● "; }
.stages li.now { color: #1a73e8; font-weight: 600; }
.stages li.now::before { content: "◐ "; }
.status { color: #555; }
.status.error { color: #c5221f; }
.places { padding-left: 20px; }
.places li { margin-bottom: 10px; }
.places .name small { color: #888; }
.places .time { color: #1a73e8; font-variant-numeric: tabular-nums; margin-right: 4px; }
.places .meta { font-size: 12px; color: #777; }
.badge { margin-left: 6px; padding: 1px 6px; border-radius: 4px; background: #fef7e0; color: #8a5a00; }
.intro { font-size: 13px; margin: 4px 0 0; color: #333; }
.intro a { font-size: 11px; color: #888; margin-left: 4px; }
.removed { font-size: 12px; color: #888; }
.timeline { list-style: none; padding: 0; margin: 0 0 12px; }
.timeline .time { color: #1a73e8; font-variant-numeric: tabular-nums; margin-right: 4px; }
.tl-start { font-size: 13px; font-weight: 600; }
.tl-leg { margin: 2px 0 2px 10px; padding: 6px 0 6px 14px; border-left: 3px solid #1a73e8; font-size: 12px; color: #555; }
.tl-leg.dashed { border-left: 3px dashed #e8710a; }
.tl-leg a { margin-left: 6px; font-size: 12px; }
.badge.est { background: #fde8d7; color: #b3460a; }
.card { border: 1px solid #e3e3e3; border-radius: 8px; padding: 10px; }
.card .num { display: inline-block; min-width: 20px; height: 20px; line-height: 20px; border-radius: 50%; background: #1a73e8; color: #fff; text-align: center; font-size: 12px; margin-right: 4px; }
.card .name small { color: #888; }
.card .meta { font-size: 12px; color: #777; margin-top: 2px; }
.card .meta.unknown { color: #a0a0a0; }
.card .gmaps { display: inline-block; margin-top: 6px; font-size: 12px; }
.card .swap { margin: 6px 0 0 10px; padding: 2px 8px; font-size: 12px; border: 1px solid #bbb; border-radius: 4px; background: #fff; cursor: pointer; }
.card .swap:disabled { color: #aaa; cursor: default; }
.again { display: flex; align-items: center; gap: 8px; margin: 0 0 12px; font-size: 12px; color: #666; }
.again .primary { padding: 6px 12px; font-size: 13px; }
.linklike { border: 0; background: none; padding: 0; color: #1a73e8; cursor: pointer; font-size: 12px; text-decoration: underline; }
.sources { font-size: 11px; color: #888; line-height: 1.5; }
.home { color: inherit; text-decoration: none; }
.turnstile { margin-top: 12px; min-height: 65px; }
.notice { border-radius: 8px; padding: 10px 12px; margin-bottom: 12px; background: #fdecea; color: #8c1d18; }
.notice.limit { background: #fef7e0; color: #7a4f00; }
.notice.relax { background: #e8f0fe; color: #174ea6; }
.notice-title { margin: 0 0 4px; font-weight: 600; }
.notice-detail { margin: 0; font-size: 13px; }
.relax { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.footer { margin-top: 16px; font-size: 12px; }
.footer a, .attributions a { color: #1a73e8; }
.panel.wide { width: 100%; max-width: 760px; margin: 0 auto; }
.attributions { font-size: 13px; line-height: 1.6; }
.attributions h2 { font-size: 16px; }
.attributions h3 { font-size: 14px; margin: 16px 0 4px; }
.attributions ul { padding-left: 18px; margin: 4px 0; }
.notice-txt { background: #f5f5f5; padding: 6px 10px; border-radius: 6px; font-size: 12px; }
.notice-txt p { margin: 2px 0; }
.map-wrap { flex: 1; position: relative; }
.map { position: absolute; inset: 0; }
.static-map { position: absolute; inset: 0; overflow: hidden; background: #f1f3f4; touch-action: none; cursor: grab; user-select: none; }
.static-map:active { cursor: grabbing; }
.static-layer { position: absolute; inset: 0; transform-origin: 0 0; }
.static-layer.anim { transition: transform .3s ease; }
@media (prefers-reduced-motion: reduce) { .static-layer.anim { transition: none; } }
.static-layer img, .static-layer svg { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; pointer-events: none; }
.static-layer text { font-family: system-ui, sans-serif; }
.zoom-ctl { position: absolute; left: 12px; bottom: 24px; display: flex; flex-direction: column; box-shadow: 0 1px 4px #0004; border-radius: 6px; overflow: hidden; }
.zoom-ctl button { width: 36px; height: 36px; border: 0; background: #fff; font-size: 20px; cursor: pointer; }
.zoom-ctl button + button { border-top: 1px solid #e3e3e3; }
.zoom-reset { position: absolute; right: 12px; top: 8px; padding: 6px 12px; border: 0; border-radius: 6px; background: #fff; box-shadow: 0 1px 4px #0004; font-size: 13px; cursor: pointer; }
.zoom-reset.live { right: auto; left: 50%; transform: translateX(-50%); }
[data-focus] { cursor: pointer; }
.selected.card { border-color: #1a73e8; box-shadow: 0 0 0 1px #1a73e8; } /* 최소 표시, 효과는 V 디자인 때 */
.selected.tl-leg { background: #e8f0fe; }
.live-btn { position: absolute; right: 12px; bottom: 24px; box-shadow: 0 1px 4px #0004; }
.live-btn.alone { right: 50%; bottom: 50%; transform: translate(50%, 50%); }
.panel.solo { width: 100%; max-width: 480px; margin: 0 auto; }
.map-note { position: absolute; top: 8px; left: 8px; margin: 0; padding: 6px 10px; background: #fffc; border-radius: 4px; font-size: 13px; }
@media (max-width: 640px) {
  .layout { flex-direction: column-reverse; }
  .panel { width: 100%; height: 55%; }
  .panel.solo { height: 100%; }
}
</style>
