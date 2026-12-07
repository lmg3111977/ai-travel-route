<script setup lang="ts">
import { onMounted, ref } from "vue";
import {
  createMapRenderer, defaultTripDate, fetchCities, initialRouteState, legPaths, reduceRoute, streamRoute,
  errorMessage, HttpError, StreamEndedError, type City, type ErrorBody, type MapRenderer, type RouteRequest,
} from "@ai-travel/core";
import ConditionForm from "./ConditionForm.vue";
import WaitingPanel from "./WaitingPanel.vue";
import ResultPanel from "./ResultPanel.vue";

const NAMBA = { lat: 34.6662, lng: 135.5013 };
const START_KO = { namba: "난바", umeda: "우메다" } as const;
const env = import.meta.env;
// 로컬 개발에서 비어 있으면 로컬 백엔드를 쓴다. 배포 빌드는 .env 값이 꼭 있어야 한다.
const apiBase = env.VITE_API_BASE_URL || (env.DEV ? "http://localhost:8000" : "");

const mapEl = ref<HTMLElement>();
const mapNote = ref("지도를 불러오는 중…");
const cities = ref<City[]>([]);
const loadError = ref("");
const screen = ref<"form" | "waiting">("form");
const state = ref(initialRouteState());
const connError = ref("");
const busy = ref(false);
const form = ref<Required<Omit<RouteRequest, "seed" | "turnstile_token">>>({
  city: "osaka", trip_date: defaultTripDate(), duration: "full", start_time: "10:00", start_point: "namba",
  budget: "mid", companion: "solo", themes: ["sight", "food"], lesser_known: "mid",
});
let renderer: MapRenderer | undefined;
let authFailed = false;

async function loadMap() {
  if (!env.VITE_GOOGLE_MAPS_BROWSER_KEY || !env.VITE_GOOGLE_MAP_ID) {
    mapNote.value = "지도 키가 없어 목록만 보여 줍니다(web-vue/.env).";
    return;
  }
  try {
    renderer = await createMapRenderer(mapEl.value!, {
      apiKey: env.VITE_GOOGLE_MAPS_BROWSER_KEY, mapId: env.VITE_GOOGLE_MAP_ID, center: NAMBA,
      onAuthFailure: () => { authFailed = true; renderer = undefined; mapNote.value = "구글 지도 인증 실패(키·허용 주소 확인)"; },
    });
    if (authFailed) renderer = undefined; // 로드 중에 인증 실패가 먼저 온 경우
    else mapNote.value = "";
  } catch (e) {
    mapNote.value = `지도를 불러오지 못했습니다: ${(e as Error).message}`;
  }
}

onMounted(async () => {
  if (!apiBase) {
    loadError.value = "VITE_API_BASE_URL이 비어 있습니다(web-vue/.env 확인).";
    return;
  }
  loadMap();
  try {
    cities.value = await fetchCities(apiBase);
  } catch (e) {
    loadError.value = `도시 목록을 불러오지 못했습니다: ${(e as Error).message}`;
  }
});

function httpErrorText(e: HttpError): string {
  try {
    const body = JSON.parse(e.body) as ErrorBody;
    if (body.type === "error") return errorMessage(body.code, body.hint);
  } catch { /* JSON이 아니면 상태 코드만 */ }
  return `서버 응답 ${e.status}`;
}

async function run() {
  busy.value = true;
  screen.value = "waiting";
  state.value = initialRouteState();
  connError.value = "";
  renderer?.clear();
  const req = { ...form.value, themes: [...form.value.themes] };
  const start = cities.value.find((c) => c.code === req.city)?.start_points[req.start_point] ?? NAMBA;
  try {
    await streamRoute(apiBase, req, (e) => {
      state.value = reduceRoute(state.value, e);
      try { // 지도 오류가 스트림을 끊어 "연결 실패"로 보이지 않게
        if (e.type === "place") renderer?.addPlace(e);
        else if (e.type === "place_removed") renderer?.removePlace(e.id);
        else if (e.type === "route") renderer?.showRoute(legPaths(e.legs, state.value.places, start), e.order, start);
      } catch (err) {
        mapNote.value = `지도에 표시하지 못했습니다: ${(err as Error).message}`;
      }
    });
  } catch (e) {
    connError.value = e instanceof HttpError ? httpErrorText(e)
      : e instanceof StreamEndedError ? "연결이 중간에 끊겼습니다. 다시 시도해 주세요."
      : `연결 실패: ${(e as Error).message}`;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <main class="layout">
    <section class="panel">
      <h1>AI 여행 루트</h1>
      <p v-if="loadError" class="status error">{{ loadError }}</p>
      <ConditionForm v-if="screen === 'form'" v-model="form" :cities="cities" :disabled="busy || !apiBase" @submit="run" />
      <ResultPanel v-else-if="state.phase === 'done'" :state="state" :start-time="form.start_time"
                   :start-label="START_KO[form.start_point]" @back="screen = 'form'" />
      <WaitingPanel v-else :state="state" :conn-error="connError" @back="screen = 'form'" />
    </section>
    <div class="map-wrap">
      <div ref="mapEl" class="map" />
      <p v-if="mapNote" class="map-note">{{ mapNote }}</p>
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
.sources { font-size: 11px; color: #888; line-height: 1.5; }
.map-wrap { flex: 1; position: relative; }
.map { position: absolute; inset: 0; }
.map-note { position: absolute; top: 8px; left: 8px; margin: 0; padding: 6px 10px; background: #fffc; border-radius: 4px; font-size: 13px; }
@media (max-width: 640px) {
  .layout { flex-direction: column-reverse; }
  .panel { width: 100%; height: 55%; }
}
</style>
