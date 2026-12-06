<script setup lang="ts">
import { onMounted, ref } from "vue";
import { createMapRenderer, streamRoute, HttpError, StreamEndedError, type MapRenderer, type Place } from "@ai-travel/core";

const NAMBA = { lat: 34.6662, lng: 135.5013 };
const env = import.meta.env;
// 로컬 개발에서 비어 있으면 로컬 백엔드를 쓴다. 배포 빌드는 .env 값이 꼭 있어야 한다.
const apiBase = env.VITE_API_BASE_URL || (env.DEV ? "http://localhost:8000" : "");

const mapEl = ref<HTMLElement>();
const places = ref<Place[]>([]);
const status = ref("지도를 불러오는 중…");
const busy = ref(false);
let renderer: MapRenderer | undefined;
let authFailed = false;

onMounted(async () => {
  if (!env.VITE_GOOGLE_MAPS_BROWSER_KEY || !env.VITE_GOOGLE_MAP_ID || !apiBase) {
    status.value = "환경변수가 비어 있습니다(web-vue/.env 확인).";
    return;
  }
  try {
    renderer = await createMapRenderer(mapEl.value!, {
      apiKey: env.VITE_GOOGLE_MAPS_BROWSER_KEY, mapId: env.VITE_GOOGLE_MAP_ID, center: NAMBA,
      onAuthFailure: () => { authFailed = true; renderer = undefined; status.value = "구글 지도 인증 실패(키·허용 주소 확인)"; },
    });
    if (authFailed) renderer = undefined; // 로드 중에 인증 실패가 먼저 온 경우
    else status.value = "준비됨";
  } catch (e) {
    status.value = `지도를 불러오지 못했습니다: ${(e as Error).message}`;
  }
});

async function run() {
  if (!renderer) return;
  busy.value = true;
  renderer.clear();
  places.value = [];
  status.value = "요청 중…";
  try {
    await streamRoute(apiBase, {
      duration: "full", start_point: "namba", budget: "mid",
      companion: "solo", themes: ["sight", "food", "cafe"], lesser_known: "mid",
    }, (e) => {
      if (e.type === "place") { renderer!.addPlace(e); places.value.push(e); }
      else if (e.type === "stage") status.value = "장소 고르는 중…";
      else if (e.type === "done") status.value = `완료 (${places.value.length}곳)`;
      else if (e.type === "error") status.value = `오류: ${e.code}`;
    });
  } catch (e) {
    status.value = e instanceof HttpError ? `서버 응답 ${e.status}`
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
      <h1>AI 여행 루트 <small>S1a 가짜 데이터</small></h1>
      <button :disabled="busy || !renderer" @click="run">추천 받기</button>
      <p class="status" data-testid="status">{{ status }}</p>
      <ol>
        <li v-for="p in places" :key="p.id">{{ p.name_ko }} <span class="theme">{{ p.theme }}</span></li>
      </ol>
    </section>
    <div ref="mapEl" class="map" />
  </main>
</template>

<style>
html, body, #app { margin: 0; height: 100%; font-family: system-ui, sans-serif; }
.layout { display: flex; height: 100%; }
.panel { width: 260px; padding: 16px; box-sizing: border-box; overflow-y: auto; }
.panel h1 { font-size: 18px; margin: 0 0 12px; }
.panel small { color: #888; font-weight: normal; font-size: 12px; }
.panel button { padding: 8px 16px; font-size: 15px; }
.status { color: #555; }
.theme { color: #888; font-size: 12px; }
.map { flex: 1; }
@media (max-width: 640px) {
  .layout { flex-direction: column-reverse; }
  .panel { width: 100%; height: 40%; }
}
</style>
