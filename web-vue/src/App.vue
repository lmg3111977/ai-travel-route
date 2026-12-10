<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, toRaw, watch } from "vue";
import {
  addSeen, applyReplace, buildReplaceRequest, dayCount, dayDate, dayPlaces, dayView, drawAll, errorNotice, formatTripDate, isMultiDay, loadSeen, replaceErrorText, replaceRoute, saveSeen, shortDate, createMapRenderer, buildRouteRequest, defaultConditions, rangeSummary, drawState, fetchCities, initialRouteState, reduceRoute, sameFocus, searchPlaces, staticMapUrl, staticMapUrlAll, staticOverlay, staticOverlayAll, streamRoute,
  HttpError, StreamEndedError, type CapKind, type City, type ConditionValues, type ErrorBody, type ErrorCode, type MapRenderer, type RelaxSuggestion,
  type LatLng, type MapFocus, type MustPick, type RouteState, splitPicks, LEGAL_DOCS, type LegalPath, legalChangeTag, minScrollDelta,
  fixText, size as sizeToken, space as spaceToken, COMMENT_STARS_MAX, FEEDBACK_PROMPT_DELAY_MS, THANKS_HOLD_MS, commentRequest, feedbackErrorText, markFeedbackAsked, reportRequest, sendFeedback, wasFeedbackAsked,
} from "@ai-travel/core";
import ConditionForm from "./ConditionForm.vue";
import WaitingPanel from "./WaitingPanel.vue";
import ResultPanel from "./ResultPanel.vue";
import TurnstileBox from "./TurnstileBox.vue";
import AttributionsPage from "./AttributionsPage.vue";
import LegalPage from "./LegalPage.vue";
import StaticMap from "./StaticMap.vue";
import ExampleDialog from "./ExampleDialog.vue";
import ReplaceDialog from "./ReplaceDialog.vue";
import ReportDialog from "./ReportDialog.vue";
import DocDialog from "./DocDialog.vue";
import TransitFixPanel from "./TransitFixPanel.vue";
import { useTransitFix } from "./useTransitFix";
import { DOC_TITLE, docLinkPath, isDocPath } from "./docs";

const OSAKA_CENTER = { lat: 34.6662, lng: 135.5013 }; // 상세 지도를 처음 열 때의 가운데(루트를 그리면 전체 보기로 옮겨 감)
const env = import.meta.env;
// 로컬 개발에서 비어 있으면 로컬 백엔드를 쓴다. 배포 빌드는 .env 값이 꼭 있어야 한다.
const apiBase = env.VITE_API_BASE_URL || (env.DEV ? "http://localhost:8000" : "");
// 비면 위젯 없이 보낸다(로컬 백엔드는 TURNSTILE_SECRET이 비면 검사를 건너뜀). 배포 빌드는 꼭 넣는다.
const siteKey = env.VITE_TURNSTILE_SITE_KEY || "";
// 라우터 없이 경로만 나눈다(Workers not_found_handling=single-page-application이 /attributions·/privacy·/terms도 index.html로 보냄)
const path = location.pathname.replace(/\/+$/, "");
const legalPath = Object.hasOwn(LEGAL_DOCS, path) ? (path as LegalPath) : null;
const changeTag = legalChangeTag(new Date()); // 약관·방침 개정 7일 전 고지: 푸터 링크 옆 "(12월 18일 변경)", 시행일부터 빈 글
const isTextPage = isDocPath(path); // 글만 있는 화면(출처·방침·약관): 지도·도시 목록을 안 씀
// 탭·방문 기록에서 화면을 구분하게 화면마다 제목(감사 A29, WCAG 2.4.2). 메인은 index.html 그대로
if (isTextPage) document.title = `${DOC_TITLE[path]} · AI 여행 루트`;

const mapEl = ref<HTMLElement>();
const mapNote = ref("");
const cities = ref<City[]>([]);
const loadError = ref("");
const screen = ref<"form" | "waiting">("form");
const state = ref(initialRouteState());
// 스트림을 열지 못했거나 도중에 끊김(서버 응답 없음·연결 실패·중간 끊김). 문구는 설계/디자인/screens/대기.md 5절
const connError = ref<{ title: string; detail: string } | null>(null);
type Refusal = { code: ErrorCode; hint: string; cap?: CapKind | null };
const refusal = ref<Refusal | null>(null); // 스트림 열기 전 거절(403·422·429)
const token = ref<string | null>(null);
const busy = ref(false);
// companion null = 고르지 않음: 그대로 null로 보냄(D-062, 서버가 프롬프트에서 동행을 뺌)
const form = ref<ConditionValues>(defaultConditions());
const chosen = ref<string[]>([]); // 사용자가 고른 조건 줄(없으면 "· 기본")
const mustPlaces = ref<MustPick[]>([]); // 꼭 갈 곳으로 고른 장소(이름까지, form.must_visit은 이 중 우리 장소의 id). 지도에서 고른 곳(D-081)도 섞여 있고 이름은 화면 메모리에만 둔다(D-083). 조건 화면을 오가도 남는다
const sentCustom = ref<string[]>([]); // 방금 보낸 custom_must_visit의 name(결과 "찾지 못함" 띠에서 지도에서 고른 곳 줄을 알아보는 데만 쓰는 화면 메모리)
const findPlaces = (city: string, q: string, signal?: AbortSignal) => searchPlaces(apiBase, city, q, { signal });
const submitting = ref(false); // [루트 만들기]·[다시 추천]·[다시 시도] 뒤 숨은 사람 확인 중(D-054 ⑯, D-066 ⑤)
const botFail = ref(false); // 숨은 사람 확인이 브라우저 쪽에서 실패(그 화면에 남아 주 버튼 위에 안내)
// 메인·대기·결과 화면은 한 번에 하나만 보이므로 확인 상자도 하나만 있다(같은 ref)
const checkBox = ref<InstanceType<typeof TurnstileBox>>();
const example = ref<InstanceType<typeof ExampleDialog>>();
const THEME_KO = { sight: "관광지", food: "맛집", cafe: "카페" } as const;
// P5 여러 날(결과.md 5절): 응답에 day가 있을 때만. 단일 루트는 multi가 false라 지금 화면 그대로.
// tab = 지금 탭("all" = [전체], 숫자 = 그 일차). 결과가 새로 오면 [전체]로 시작한다
const tab = ref<"all" | number>("all");
const multi = computed(() => isMultiDay(state.value));
/** 지도 한 장의 이름: 단일 루트 "one", [전체] "all", 일차 "1"~"7"(정적 지도 메모리 캐시 키). */
const curKey = computed(() => (!multi.value ? "one" : tab.value === "all" ? "all" : String(tab.value)));
const viewOf = (k: string): RouteState => (k === "one" ? state.value : dayView(state.value, Number(k)));
const llOf = (v: RouteState): LatLng | null => (v.start ? { lat: v.start.lat, lng: v.start.lng } : null);
/** 지금 시간표·지도가 보는 상태(일차 탭이면 그날만, 그 밖에는 전체 상태 그대로). */
const curView = computed(() => (curKey.value === "all" ? state.value : viewOf(curKey.value)));
const cityNames = computed(() => Object.fromEntries(cities.value.map((c) => [c.code, c.name_ko])));
/** 결과 머리 아래 조건 요약 한 줄(D-059 ③). 도시를 맨 앞에(제목에 도시 이름이 없어서, 결과.md 5절 [제안]). */
const condSummary = computed(() => {
  const f = form.value;
  const city = cities.value.find((c) => c.code === f.city)?.name_ko ?? "오사카";
  const themes = (["sight", "food", "cafe"] as const).filter((t) => f.themes.includes(t)).map((t) => THEME_KO[t]).join(", ");
  if (multi.value) { // 출발지는 날마다 달라 뺀다(D-079)
    const n = dayCount(state.value);
    return `${city} · ${shortDate(f.trip_date)}–${shortDate(dayDate(f.trip_date, n))}(${n}일) · ${themes} · ${rangeSummary(f)}`;
  }
  // P4: 출발점은 서버가 고른다(route.start). 없으면 출발 칸을 통째로 뺀다
  const start = state.value.start ? `${state.value.start.name_ko} 출발 · ` : "";
  return `${city} · ${formatTripDate(f.trip_date)} · ${f.duration === "half" ? "반나절" : "하루"} · ${start}${themes} · ${rangeSummary(f)}`;
});
/** 지도 대체 글(그 지도 것): 단일 "루트 지도: …", 일차 "루트 지도({d}일차): …", [전체] "루트 지도(전체 {days}일): 총 {N}곳을 날짜별 색으로 표시". */
function paneAlt(k: string): string {
  if (k === "all") return `루트 지도(전체 ${dayCount(state.value)}일): 총 ${state.value.places.length}곳을 날짜별 색으로 표시`;
  const v = viewOf(k), n = v.places.length, label = k === "one" ? "루트 지도" : `루트 지도(${k}일차)`;
  return v.start ? `${label}: ${v.start.name_ko} 출발, ${n}곳을 번호 순서로 연결` : `${label}: ${n}곳을 번호 순서로 연결`;
}
// R2a: 이미 본 장소 id(이 탭의 sessionStorage에만, 서버에 사용자별로 남기지 않음 D-018)
const sessionStore = (() => { try { return window.sessionStorage; } catch { return undefined; } })();
const seen = ref<string[]>(loadSeen(sessionStore));
const lastExcluded = ref(0); // 지금 화면 결과를 낸 요청이 뺀 본 장소 수(후보 부족 안내에서 초기화 버튼을 보일지)
const replacing = ref<string | null>(null); // R2b: 바꾸는 중인 장소 id
const changedId = ref<string | null>(null); // 마지막으로 바꿔 넣은 장소(결과 화면에 "변경함" 표시)
const replaceError = ref("");
const replaceErrorId = ref<string | null>(null); // 실패 문구를 띄울 카드(감사 A8: 누른 카드 안에)
const replaceMsg = ref(""); // 바꾼 결과를 화면 읽기에 알리는 한 줄(감사 A22, 접근성 R6)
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
// 지금 보여 주는 결과의 출발 좌표(서버가 고른 출발점, 없으면 null = 출발 핀·선 없음)
const startLL = computed<LatLng | null>(() => llOf(curView.value));
// D-044: 지도 영역은 결과 화면에만. 기본은 정적 이미지, [상세 지도 보기] 뒤에만 라이브 지도
const showMap = computed(() => !isTextPage && screen.value === "waiting" && state.value.phase === "done");
const liveMap = ref(false);
// 정적 지도 이미지는 지도 한 장(단일 "one"·[전체] "all"·일차)마다 처음 볼 때 한 번만 받아 메모리에 둔다(D-025 저장 없음, 탭을 오가도 재요청 0).
// loaded = 받은(받는) 지도의 이름 → 버전. 바꾸기로 경로가 바뀐 날과 "all"은 지우고 다음에 다시 볼 때 받는다(미리 받지 않음)
const loaded = ref<Record<string, number>>({});
const failedKeys = ref<Record<string, boolean>>({});
let imgVer = 0;
// 결과 화면에서만 만든다: 숨은 지도 칸의 <img>도 브라우저가 받아 와서, 대기 중 장소마다 이미지 요청이 생긴다
// 이미지 크기 = 지도 칸 비율(민규 2026-12-10 "칸에 맞추고"). 칸 크기는 결과마다 처음 보일 때 한 번만 재서 고정한다:
// 창·칸 크기가 바뀌어도 주소가 안 바뀌어 다시 받지 않고(정적 지도 일일 쿼터), 받은 뒤 크기 차이는 StaticMap이 cover로 채운다
const mapWrap = ref<HTMLElement>();
const mapBox = ref<{ w: number; h: number } | null>(null);
const measureMap = () => { mapBox.value = { w: mapWrap.value?.clientWidth ?? 0, h: mapWrap.value?.clientHeight ?? 0 }; };
// 새 추천(run)을 시작할 때만 지운다(아래 run). 같은 추천 안의 바꾸기로 state가 갱신돼도 칸 크기는 그대로 둬서, 안 바뀐 날의 이미지 주소가 안 변한다(재요청 0)
// v-show의 display 바뀜은 이 갱신의 후처리에서 적용되므로, 한 틱 뒤(보이게 된 다음)에 잰다
watch([showMap, mapBox], () => { if (showMap.value && !mapBox.value) nextTick(() => { if (showMap.value && !mapBox.value) measureMap(); }); }, { flush: "post" });
function paneSrc(k: string): string {
  const key = env.VITE_GOOGLE_MAPS_BROWSER_KEY, box = mapBox.value;
  if (!showMap.value || !key || !box) return "";
  if (k === "all") return staticMapUrlAll(state.value, { key, box });
  const v = viewOf(k);
  return staticMapUrl(v, llOf(v), { key, box });
}
function paneOverlay(k: string) {
  if (!paneSrc(k)) return { lines: [], pins: [] };
  if (k === "all") return staticOverlayAll(state.value, mapBox.value ?? undefined, (l, d) => fxCorrected(l, d));
  const v = viewOf(k), day = k === "one" ? null : Number(k);
  return staticOverlay(v, llOf(v), mapBox.value ?? undefined, (l) => fxCorrected(l, day)); // 보정한 구간은 파랑 점선(5-1-7)
}
const startTitleOf = (k: string) => (k === "all" ? undefined : viewOf(k).start ? `${viewOf(k).start!.name_ko} 출발` : undefined);
const staticFailed = computed(() => !!failedKeys.value[curKey.value]);
const canStatic = computed(() => !!paneSrc(curKey.value) && !staticFailed.value); // 기본 지도(정적 이미지)를 보여 줄 수 있는지
/** 지금 지도를 처음 보는 거라면 받기 시작(상세 지도를 보는 중에는 받지 않고, 기본 지도로 돌아올 때 받는다). */
function ensureLoaded() {
  if (canStatic.value && !liveMap.value && !(curKey.value in loaded.value)) loaded.value = { ...loaded.value, [curKey.value]: ++imgVer };
}
watch([canStatic, liveMap, curKey], ensureLoaded, { immediate: true });
/** 바꾸기로 경로가 바뀐 날(과 [전체])의 메모리 지도를 버린다. */
function dropMaps(day: number) {
  const { [String(day)]: _d, all: _a, ...rest } = loaded.value;
  const { [String(day)]: _fd, all: _fa, ...restFailed } = failedKeys.value;
  loaded.value = rest;
  failedKeys.value = restFailed;
  ensureLoaded();
}
const placeNames = computed(() => Object.fromEntries(state.value.places.map((p) => [p.id, p.name_ko])));
// 상세 지도에 마지막으로 그린 결과·지도 이름·강조(메모리에만). 기본↔상세를 오가도 같은 결과면 다시 그리지 않는다(구글 재요청 없음)
let drawn: { s: RouteState; key: string; fixed: string } | undefined;
let liveFocus: MapFocus | null = null;
const same = (a: MapFocus | null, b: MapFocus | null) => a === b || sameFocus(a, b);
// 결과 카드를 누르면 지도에서 강조(이동 카드 = 그 선만 진하게·확대, 장소 카드 = 그 위치로). 같은 카드·지도 밖을 누르면 해제
const focus = ref<MapFocus | null>(null);
const liveMoved = ref(false); // 라이브 지도가 전체 보기에서 벗어났는지(위치 초기화 버튼)
function pick(f: MapFocus) { focus.value = sameFocus(focus.value, f) ? null : f; }
// 대중교통 [추정] 구간 보정(결과.md 5-1): 값은 이 화면 메모리에만(저장소·서버 0). 보정 중인 구간은 지도·시간표에서 고른 구간으로 보인다
const {
  say: fxSay, fix, msg: fxMsg, drop: fxDrop, hiding: fxHiding, flash: fxFlash, chips: fxChips, open: fxOpen, info: fxInfo, banner: fxBanner, remaining: fxRemaining, desktop: fxDesktop,
  corrected: fxCorrected, correctionOf: fxCorrectionOf, openPanel: fxOpenPanel, move: fxMove, closePanel: fxClosePanel, confirm: fxConfirm, dismissTouch: fxDismissTouch,
} = useTransitFix({ state, tab, selectTab: (t) => selectTab(t), focusLeg: (to) => { focus.value = to ? { kind: "leg", to } : null; } });
watch(replaceMsg, (m) => { if (!m) fxDrop.value = ""; }, { flush: "sync" }); // 바꾸기 알림이 지워지면 이어 읽던 알림도 지운다
watch(() => Object.keys(fix.value.items).join("~"), () => redrawLive()); // 보정한 구간 선 색(파랑 점선)이 상세 지도에도 반영
/** 보정 패널이 지도 오른쪽을 가린 폭(px). 실제로 재서(지도 틀 오른쪽 − 패널 왼쪽), 못 재면 토큰(패널 폭 + 여백)으로, 지도 틀 폭보다는 작게(결과.md 5-1-5). */
const fixPad = ref(0);
function measureFixPad() {
  const tok = parseFloat(sizeToken.panel) + parseFloat(spaceToken.xxl);
  const panel = document.querySelector<HTMLElement>(".fix-panel");
  const frame = [...document.querySelectorAll<HTMLElement>('[data-testid="static-map-frame"]')].find((f) => f.offsetWidth > 0) ?? document.querySelector<HTMLElement>('[data-testid="static-map-frame"]');
  const fw = frame?.clientWidth || Infinity;
  const measured = panel && frame ? frame.getBoundingClientRect().right - panel.getBoundingClientRect().left : 0;
  const p = measured > 0 ? measured : tok;
  fixPad.value = Math.max(0, Math.min(p, fw - 1));
}
watch(fxOpen, (o) => { if (o) { measureFixPad(); void nextTick(measureFixPad); } });
onMounted(() => window.addEventListener("resize", measureFixPad));
onBeforeUnmount(() => window.removeEventListener("resize", measureFixPad));
function onLayoutClick(e: MouseEvent) {
  const t = e.target as Element;
  // 문서 팝업 링크·팝업 안 클릭은 고른 카드를 그대로 둔다(팝업을 닫으면 보던 그대로)
  if (focus.value && !t.closest(".map-wrap, [data-focus], .doc-links, dialog.doc, .fix-panel, .fix-banner-wrap")) focus.value = null;
}
const docDlg = ref<InstanceType<typeof DocDialog>>();
function openDoc(e: MouseEvent) {
  const p = docLinkPath(e);
  if (p && docDlg.value) { e.preventDefault(); void docDlg.value.open(p, (e.target as Element).closest("a")); }
}
watch(fxOpen, () => { if (liveMap.value && renderer && focus.value) { renderer.setInsetRight?.(fxOpen.value ? fixPad.value : 0); renderer.focus(focus.value); } }, { flush: "post" }); // 패널을 열고 닫을 때 같은 구간도 다시 맞춘다
watch(focus, (f) => { if (liveMap.value && renderer) { renderer.setInsetRight?.(fxOpen.value ? fixPad.value : 0); renderer.focus(f); liveFocus = f; } });
/** 지도(기본·상세)의 번호를 누름 = 카드를 누른 것과 같음. 고른 카드가 시간표 칸에서 잘려 있으면 잘린 만큼만 스크롤한다. */
/** 날짜 탭 바꾸기: 고른 카드를 풀고(번호는 날마다 ①부터) 지도를 그 탭 것으로. 상세 지도는 다시 불러오지 않고 핀·선만 바꾼다. */
function selectTab(t: "all" | number) {
  if (tab.value === t || replacing.value) return;
  tab.value = t;
  focus.value = null;
  if (liveMap.value) redrawLive();
}
async function pickFromMap(id: string, day?: number) {
  if (multi.value && tab.value === "all" && day != null) { // [전체] 지도 핀: 그 일차 탭으로 가서 그 장소 카드를 고른다
    selectTab(day);
    await nextTick();
  }
  pick({ kind: "place", id });
  if (!focus.value) return; // 해제는 스크롤하지 않는다
  await nextTick();
  const box = document.querySelector<HTMLElement>(".panel-scroll");
  const card = document.querySelector(`[data-place="${id}"]`);
  if (!box || !card) return;
  const top = minScrollDelta(box.getBoundingClientRect(), card.getBoundingClientRect());
  const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  if (top) box.scrollBy({ top, behavior: reduce ? "auto" : "smooth" });
}

// L7 의견(D-061): 첫 결과 뒤 한 번 묻는 별점 창(탭당 한 번, sessionStorage. rec마다 한 번, 제출 뒤 못 바꿈)
const stars = ref(0);
const fb = ref<"idle" | "sending" | "thanks" | "leaving" | "done">("idle");
const voteMsg = ref("");
const prompt = ref(false);
// 별점이 3점 이하면 별점 저장 뒤 글 의견 창이 열린다(off 닫힘 → idle 쓰는 중 → sending → thanks → leaving → off)
const comment = ref<"off" | "idle" | "sending" | "thanks" | "leaving">("off");
const commentText = ref("");
const commentMsg = ref("");
const report = ref<InstanceType<typeof ReportDialog>>();
const replaceAsk = ref<InstanceType<typeof ReplaceDialog>>();

/** D-068 [다른 곳으로 바꾸기]: 먼저 이유를 묻는다. 폐업이면 신고(closed)를 보내고(실패해도 바꾸기는 함) 바꾼다. */
function askReplace(id: string) {
  const p = state.value.places.find((x) => x.id === id);
  if (p) replaceAsk.value?.open({ id, name_ko: p.name_ko });
}
function onReplaceChoice(p: { id: string; name_ko: string }, closed: boolean) {
  const recId = state.value.recId;
  if (closed && recId) {
    sendFeedback(apiBase, reportRequest(recId, p.id, "closed", "")).catch((e) => console.error("폐업 신고 보내기 실패", e));
  }
  void replacePlace(p.id);
}
const LEAVE_MS = 300; // 감사 문구가 내려가는 시간(App.vue .thanks.leaving 애니메이션과 같게)
let feedbackAsked = wasFeedbackAsked(sessionStore); // 저장이 막혀도 이 화면에서는 한 번만
let promptTimer: ReturnType<typeof setTimeout> | undefined;
let thanksTimer: ReturnType<typeof setTimeout> | undefined;
function closePrompt() {
  clearTimeout(promptTimer);
  prompt.value = false;
}
function closeComment() {
  clearTimeout(thanksTimer);
  comment.value = "off";
  commentText.value = "";
  commentMsg.value = "";
}
// 화면이 내려간 뒤 타이머가 남아 저장값을 쓰지 않게(테스트에서 앞 화면의 타이머가 뒤 테스트를 깨뜨렸음)
onBeforeUnmount(() => { clearTimeout(promptTimer); clearTimeout(thanksTimer); });
// 결과가 다 그려지고 몇 초 뒤에 묻는다. 그 전에 결과 화면을 떠나면(다시 추천·조건 바꾸기) 묻지 않고 다음 결과로 미룬다
watch(showMap, (on) => {
  closePrompt();
  closeComment();
  if (!on || feedbackAsked) return;
  promptTimer = setTimeout(() => {
    feedbackAsked = true;
    markFeedbackAsked(sessionStore);
    if (fb.value === "idle") prompt.value = true; // 이미 결과 화면에서 별점을 냈으면 묻지 않는다
  }, FEEDBACK_PROMPT_DELAY_MS);
});

// 제출 → 감사 문구가 올라와 THANKS_HOLD_MS(2초) 머문 뒤 내려가고(LEAVE_MS) 묻기 창이 사라진다
async function rate() {
  const recId = state.value.recId;
  if (!recId || fb.value !== "idle" || !stars.value) return;
  fb.value = "sending";
  voteMsg.value = "";
  try {
    await sendFeedback(apiBase, { rec_id: recId, kind: "rating", stars: stars.value });
    if (state.value.recId !== recId) return; // 그사이 새 추천을 받았으면 옛 응답은 버린다(run이 단계를 되돌림)
    if (stars.value <= COMMENT_STARS_MAX) { // 낮은 별점: 감사 문구 대신 글 의견 창을 연다(별점은 이미 저장됨)
      fb.value = "done";
      prompt.value = false;
      comment.value = "idle";
      return;
    }
    fb.value = "thanks";
    thanksTimer = setTimeout(() => {
      fb.value = "leaving";
      thanksTimer = setTimeout(() => { fb.value = "done"; prompt.value = false; }, LEAVE_MS);
    }, THANKS_HOLD_MS);
  } catch (e) {
    if (!(e instanceof HttpError)) console.error("의견 보내기 실패", e);
    if (state.value.recId !== recId) return;
    fb.value = "idle";
    voteMsg.value = feedbackErrorText(e);
  }
}

// 글 의견 보내기: 글은 rec마다 첫 것만 서버가 받는다. 보낸 뒤 감사 문구가 올라와 2초 머문 뒤 내려가고 창이 사라진다
async function sendComment() {
  const recId = state.value.recId;
  const req = recId ? commentRequest(recId, commentText.value) : null;
  if (!recId || !req || comment.value !== "idle") return;
  comment.value = "sending";
  commentMsg.value = "";
  try {
    await sendFeedback(apiBase, req);
    if (state.value.recId !== recId) return;
    comment.value = "thanks";
    thanksTimer = setTimeout(() => {
      comment.value = "leaving";
      thanksTimer = setTimeout(closeComment, LEAVE_MS);
    }, THANKS_HOLD_MS);
  } catch (e) {
    if (!(e instanceof HttpError)) console.error("글 의견 보내기 실패", e);
    if (state.value.recId !== recId) return;
    comment.value = "idle";
    commentMsg.value = feedbackErrorText(e);
  }
}

async function loadMap() {
  if (!env.VITE_GOOGLE_MAPS_BROWSER_KEY || !env.VITE_GOOGLE_MAP_ID) {
    mapNote.value = "지도 키가 없어 상세 지도를 볼 수 없습니다(web-vue/.env).";
    return;
  }
  mapNote.value = "지도를 불러오는 중…";
  try {
    renderer = await createMapRenderer(mapEl.value!, {
      apiKey: env.VITE_GOOGLE_MAPS_BROWSER_KEY, mapId: env.VITE_GOOGLE_MAP_ID, center: OSAKA_CENTER,
      onMoved: (m) => { liveMoved.value = m; },
      onPick: (id, day) => { void pickFromMap(id, day); },
      // 로드가 끝난 뒤에 와도 정적 지도로 돌아가게 liveMap도 끈다
      onAuthFailure: () => { authFailed = true; renderer = undefined; liveMap.value = false; mapNote.value = "구글 지도 인증 실패(키·허용 주소 확인)"; },
    });
    if (authFailed) renderer = undefined; // 로드 중에 인증 실패가 먼저 온 경우
    else mapNote.value = "";
  } catch (e) {
    mapNote.value = `상세 지도를 불러오지 못했습니다(새로고침 후 다시 시도): ${(e as Error).message}`;
  }
}

/** 라이브 지도를 지금 결과·강조에 맞춘다(열 때·바꾸기 뒤). 결과가 바뀌었을 때만 처음부터 다시 그린다. */
function redrawLive() {
  if (!liveMap.value || !renderer) return;
  try {
    const s = toRaw(state.value), key = curKey.value, fixed = Object.keys(fix.value.items).join("~");
    if (drawn?.s !== s || drawn.key !== key || drawn.fixed !== fixed) {
      if (key === "all") drawAll(renderer, s, (l, d) => fxCorrected(l, d));
      else { const v = key === "one" ? s : dayView(s, Number(key)); drawState(renderer, v, llOf(v), v.start?.name_ko, (l) => fxCorrected(l, key === "one" ? null : Number(key))); }
      drawn = { s, key, fixed };
      liveFocus = null; // 다시 그리면 전체 보기·강조 없음
    }
    if (!same(liveFocus, focus.value)) { renderer.focus(focus.value); liveFocus = focus.value; } // 기본 지도에서 바꾼 강조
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
// 전환 버튼 하나: 기본 지도로 돌아갈 때는 지도·이미지를 숨기기만 한다(v-show, 버리지 않아 다시 부르지 않음)
function toggleMap() {
  if (liveMap.value) liveMap.value = false;
  else void openLiveMap();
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
    console.error("도시 목록 불러오기 실패", e); // 원문 오류는 콘솔에만(감사 A20)
    loadError.value = "도시 목록을 불러오지 못해 시작할 수 없어요. 새로고침해 주세요.";
  }
});

function refusalOf(e: HttpError): Refusal | null {
  try {
    const body = JSON.parse(e.body) as ErrorBody;
    if (body.type === "error") return { code: body.code, hint: body.hint, cap: body.cap };
  } catch { /* JSON이 아니면 상태 코드만 */ }
  return null;
}

function markChosen(keys: string[]) {
  chosen.value = [...new Set([...chosen.value, ...keys.filter((k) => k !== "budget" && k !== "lesser_known")])];
}

/** 누른 버튼이 사라지거나 비활성이 돼 초점이 문서 처음(BODY)으로 떨어졌을 때(또는 아직 within 안에 있을 때)만
 * el로 옮긴다(감사 A7, WCAG 2.4.3). 사용자가 그사이 다른 곳으로 옮긴 초점은 건드리지 않는다. */
function focusIfLost(el: Element | null | undefined, within?: Element | null) {
  const a = document.activeElement;
  if (el instanceof HTMLElement && (!a || a === document.body || !!within?.contains(a))) el.focus();
}

/** 조건 화면으로 돌아감([조건 바꾸기]·조건 완화·예시 채우기): 누른 버튼이 사라지므로 초점은 조건 화면 제목으로. */
async function toForm() {
  screen.value = "form";
  await nextTick();
  focusIfLost(document.getElementById("title"));
}

function applyRelax(patch: RelaxSuggestion["patch"]) {
  form.value = { ...form.value, ...patch };
  markChosen(Object.keys(patch));
  toForm();
}

/** 예시 루트 창 [이 조건으로 채우기]: 반나절·관광지+맛집으로 채운다(날짜·꼭 갈 곳은 그대로, 출발은 채우지 않음 P4). */
function fillExample() {
  form.value = { ...form.value, duration: "half", days: null, themes: ["sight", "food"] };
  markChosen(["duration", "themes"]);
  toForm();
}

/** 숨은 사람 확인(D-054 ⑯, 결과·대기는 D-066 ⑤)을 돌려 통과하면 true. 브라우저 쪽에서 실패하면 그 화면에 남아 안내한다. */
async function passCheck(): Promise<boolean> {
  botFail.value = false;
  if (!siteKey) return true;
  const at = `${screen.value}/${showMap.value}`; // 확인 중에 화면을 떠나면(조건 바꾸기 등) 결과를 버린다
  const pressed = document.activeElement; // 확인 중 비활성이 돼 초점을 잃는 누른 버튼(실패하면 되돌려 줌, 감사 A7)
  submitting.value = true;
  let t: string | null | undefined = null;
  try {
    t = await checkBox.value?.run();
  } catch (e) {
    console.error("사람 확인 실행 실패", e); // 원 오류는 콘솔에, 화면은 확인 실패 안내
  } finally {
    submitting.value = false;
  }
  if (at !== `${screen.value}/${showMap.value}`) return false;
  if (!t) {
    botFail.value = true;
    await nextTick();
    focusIfLost(pressed);
  }
  return !!t;
}

/** [루트 만들기]: 숨은 사람 확인을 지나면 보낸다. */
async function submit() {
  if (await passCheck()) run();
}
// 다른 화면으로 넘어가면 지난 화면의 확인 실패 안내는 지운다
watch([screen, showMap], () => { botFail.value = false; });

function remember(ids: string[]) {
  seen.value = addSeen(seen.value, ids);
  saveSeen(sessionStore, seen.value);
}

function resetSeen() {
  seen.value = [];
  saveSeen(sessionStore, []);
}

/** 같은 조건으로 다시 추천([다시 추천]·[다시 시도]): 숨은 사람 확인을 지나면 지금까지 본 장소를 빼고 보낸다. 새 seed는 서버가 만든다. */
async function again(reset = false) {
  if (!(await passCheck())) return;
  if (reset) resetSeen();
  run([...seen.value]);
}

async function replacePlace(id: string) {
  const recId = state.value.recId;
  if (!recId || replacing.value) return;
  replacing.value = id;
  replaceError.value = "";
  replaceErrorId.value = null;
  replaceMsg.value = "";
  let focusOn: { id: string; what: "pick" | "replace" } | null = null;
  try {
    // 여러 날이면 지금 탭의 날(day)과 그날 장소만 보낸다. 바꾸는 중에는 탭이 잠겨 있어 응답이 다른 날에 붙지 않는다
    const day = multi.value && typeof tab.value === "number" ? tab.value : null;
    const res = await replaceRoute(apiBase, buildReplaceRequest(state.value, recId, id, [...seen.value], day));
    if (state.value.recId !== recId) return; // 그사이 새 추천을 받았으면 옛 응답은 버린다
    focus.value = null; // 루트가 바뀌면 강조를 푼다
    state.value = applyReplace(state.value, res, day);
    changedId.value = res.place.id;
    const n = (day != null ? dayPlaces(state.value, day) : state.value.places).findIndex((p) => p.id === res.place.id) + 1;
    replaceMsg.value = `${day != null ? `${day}일차 ` : ""}${n}번 장소가 ${res.place.name_ko}${ro(res.place.name_ko)} 바뀌었어요.`;
    focusOn = { id: res.place.id, what: "pick" }; // 누른 버튼이 바뀐 카드 안이니 그 카드로(감사 A7)
    remember([res.place.id]);
    if (day != null) dropMaps(day); // 그날과 [전체]의 메모리 지도를 버림(미리 받지 않고 다시 볼 때 받는다)
    else failedKeys.value = {}; // 새 주소로 정적 이미지를 다시 받아 본다(단일 루트는 주소가 상태에서 다시 만들어짐)
    redrawLive();
  } catch (e) {
    if (!(e instanceof HttpError)) console.error("바꾸기 실패", e); // 화면 쪽 오류가 같은 안내 문구에 묻히지 않게
    if (state.value.recId === recId) {
      replaceError.value = replaceErrorText(e);
      replaceErrorId.value = id;
      focusOn = { id, what: "replace" };
    }
  } finally {
    replacing.value = null;
  }
  if (!focusOn) return;
  await nextTick(); // 바꾸는 동안 버튼이 비활성이라 초점이 BODY로 떨어질 수 있다
  const card = document.querySelector(`[data-place="${focusOn.id}"]`);
  focusIfLost(card?.querySelector(`[data-testid="${focusOn.what}"]`), card);
}

/** 받침에 따라 "로"/"으로"(ㄹ 받침은 "로"). 한글로 끝나지 않으면 "(으)로". */
function ro(word: string) {
  const c = word.trim().charCodeAt(word.trim().length - 1) - 0xac00;
  if (!(c >= 0 && c < 11172)) return "(으)로";
  return c % 28 === 0 || c % 28 === 8 ? "로" : "으로";
}

async function run(excludeIds: string[] = []) {
  const turnstileToken = token.value; // 조건 화면이 사라지면 위젯이 토큰을 지운다
  busy.value = true;
  screen.value = "waiting";
  state.value = initialRouteState();
  mapBox.value = null; // 새 추천: 결과가 보일 때 칸 크기를 다시 잰다(아래 [showMap, mapBox] 감시)
  connError.value = null;
  refusal.value = null;
  botFail.value = false;
  replaceError.value = "";
  replaceErrorId.value = null;
  replaceMsg.value = "";
  changedId.value = null;
  clearTimeout(thanksTimer);
  stars.value = 0;
  fb.value = "idle";
  voteMsg.value = "";
  closeComment();
  lastExcluded.value = excludeIds.length;
  focus.value = null;
  liveMoved.value = false;
  liveMap.value = false; // 새 추천은 늘 정적 지도로 시작하고, 대기 중에는 라이브 지도에 그리지 않는다
  loaded.value = {};
  failedKeys.value = {};
  tab.value = "all";
  renderer?.clear();
  drawn = undefined;
  liveFocus = null;
  const custom = splitPicks(mustPlaces.value).custom;
  sentCustom.value = custom.map((c) => c.name);
  const req = buildRouteRequest(form.value, { turnstile_token: turnstileToken, exclude_ids: excludeIds, custom_must_visit: custom });
  try {
    await streamRoute(apiBase, req, (e) => {
      state.value = reduceRoute(state.value, e);
    });
  } catch (e) {
    refusal.value = e instanceof HttpError ? refusalOf(e) : null;
    if (!refusal.value) {
      console.error("루트 요청 실패", e); // 원문 오류는 콘솔에만(화면은 할 일을 말하는 문구)
      const n = state.value.places.length;
      connError.value = e instanceof StreamEndedError
        ? { title: "연결이 끊겼어요",
            detail: `${n ? `받은 장소 ${n}곳은 아래에 남겨 두었어요. ` : ""}[다시 시도]를 누르면 루트를 처음부터 다시 만들어요.` }
        : { title: "루트를 만드는 쪽에 문제가 생겼어요", detail: "잠시 뒤 [다시 시도]를 눌러 주세요. 계속되면 조건을 바꿔 보세요." };
    }
  } finally {
    busy.value = false;
    if (state.value.phase === "done") remember(state.value.places.map((p) => p.id));
  }
}
</script>

<template>
  <main class="layout" :class="{ result: showMap, doc: !showMap && !isTextPage, 'fix-open': showMap && fxOpen }" @click="onLayoutClick">
    <!-- 글만 있는 화면(출처·방침·약관) -->
    <section v-if="isTextPage" class="panel wide">
      <h1><a href="/" class="home">AI 여행 루트</a></h1>
      <LegalPage v-if="legalPath" :path="legalPath" />
      <AttributionsPage v-else />
      <footer class="footer"><a href="/attributions" data-testid="attributions-link">출처·라이선스</a> ·
        <a href="/privacy" data-testid="privacy-link"><strong>개인정보처리방침</strong><small v-if="changeTag" class="chg">{{ changeTag }}</small></a> ·
        <a href="/terms" data-testid="terms-link">이용약관<small v-if="changeTag" class="chg">{{ changeTag }}</small></a></footer>
    </section>
    <!-- 메인(조건)·대기: 가운데 열(D-059 ⑥ size-col) -->
    <section v-else-if="!showMap" class="page">
      <header class="top"><a href="/" class="home">AI 여행 루트</a></header>
      <div class="page-main"><div class="col">
        <p v-if="loadError" class="band" role="alert">{{ loadError }}</p>
        <ConditionForm v-if="screen === 'form'" v-model="form" v-model:chosen="chosen" v-model:places="mustPlaces" :cities="cities" :search-places="findPlaces"
                       :disabled="busy || !apiBase || !cities.length" :submitting="submitting"
                       @submit="submit" @example="example?.open()">
          <template #check><TurnstileBox v-if="siteKey" ref="checkBox" v-model="token" :site-key="siteKey"
                                         :failed="botFail" action="[루트 만들기]를" /></template>
        </ConditionForm>
        <WaitingPanel v-else :state="state" :conn-error="connError" :refusal="refusal" :form="form"
                      :excluded="lastExcluded" :again-disabled="busy || submitting" :halted="halted"
                      @back="toForm" @relax="applyRelax" @reset-again="again(true)" @retry="again()" @example="example?.open()">
          <template #check><TurnstileBox v-if="siteKey && canAgain" ref="checkBox" v-model="token" :site-key="siteKey"
                                         :failed="botFail" :action="halted ? '[다시 시도]를' : '[본 장소도 다시 넣고 다시 추천]을'" /></template>
        </WaitingPanel>
      </div></div>
      <footer class="ft doc-links" @click="openDoc"><a href="/attributions" data-testid="attributions-link">출처·라이선스</a>
        <a href="/terms" data-testid="terms-link">이용약관<small v-if="changeTag" class="chg">{{ changeTag }}</small></a>
        <a href="/privacy" data-testid="privacy-link"><strong>개인정보처리방침</strong><small v-if="changeTag" class="chg">{{ changeTag }}</small></a></footer>
    </section>
    <!-- 결과: 시간표 왼쪽 400px + 오른쪽 지도 무대(D-078), 버튼은 아래 고정 띠(D-059 ④) -->
    <section v-else class="panel">
      <ResultPanel :state="state" :conditions="condSummary" :range="form.range" :tab="tab" :req-city="form.city" :city-names="cityNames" :custom-sent="sentCustom" @tab="selectTab"
                   :start-label="curView.start?.name_ko ?? null" :trip-date="form.trip_date" :replacing="replacing" :changed-id="changedId" :replace-error="replaceError"
                   :replace-error-id="replaceErrorId" :replace-msg="replaceMsg && fxDrop ? `${replaceMsg} ${fxDrop}` : replaceMsg"
                   :seen-count="seen.length" :focus="focus" @focus="pick" :again-disabled="busy || !!replacing || submitting"
                   :stars="stars" :fb="fb" :vote-msg="voteMsg" :prompt="prompt && !fxOpen"
                   :banner="fxBanner" :hiding="fxHiding" :desktop="fxDesktop" :fix-msg="fxMsg" :flash="fxFlash" :fix-of="fxCorrectionOf"
                   @fix-open="fxOpenPanel" @fix-dismiss="fxDismissTouch"
                   :comment="comment" :comment-text="commentText" :comment-msg="commentMsg"
                   @comment-text="(v) => (commentText = v)" @send-comment="sendComment" @close-comment="closeComment"
                   @stars="(v) => (stars = v)" @rate="rate" @report="(p) => report?.open(p)" @close-prompt="closePrompt"
                   @back="toForm" @again="again()" @reset-seen="resetSeen" @replace="askReplace">
        <template #check><TurnstileBox v-if="siteKey && canAgain" ref="checkBox" v-model="token" :site-key="siteKey"
                                       :failed="botFail" action="[다시 추천]을" /></template>
        <template #footer>
          <!-- 누르면 팝업(DocDialog), 주소로 직접 들어오면 페이지(메인·대기 바닥 .ft도 같음) -->
          <span class="doc-links" @click="openDoc"><a href="/attributions" data-testid="attributions-link">출처·라이선스</a> ·
            <a href="/terms" data-testid="terms-link">이용약관<small v-if="changeTag" class="chg">{{ changeTag }}</small></a> ·
            <a href="/privacy" data-testid="privacy-link"><strong>개인정보처리방침</strong><small v-if="changeTag" class="chg">{{ changeTag }}</small></a></span>
        </template>
      </ResultPanel>
    </section>
    <!-- 대중교통 구간 보정 패널(결과.md 5-1-5, 비모달): 시간표 바로 뒤에 두고(Tab 순서) CSS로 지도 무대 오른쪽에 얹는다. 막·초점 가두기·바깥 클릭 닫기 없음 -->
    <TransitFixPanel v-if="showMap && fxOpen && fxInfo" :leg-key="fxInfo.key" :from="fxInfo.from" :to="fxInfo.to" :url="fxInfo.url" :remaining="fxRemaining.length"
                     @close="fxClosePanel()" @move="fxMove" @read="(a: number, b: number) => fxSay(fixText.read(a, b))" @confirm="fxConfirm" />
    <!-- 지도 무대(D-078): 머리 줄(오른쪽 위 브랜드) · 둥근 지도 · 오른쪽 세로 칸과 아래 띠는 광고·기능용으로 비워 둔 자리 -->
    <div v-show="showMap" class="stage">
     <header class="stage-top"><a href="/" class="home" data-testid="brand-link">AI 여행 루트</a></header>
     <div ref="mapWrap" class="map-wrap" data-testid="map-area">
      <!-- 기본 지도는 상세 지도를 보는 동안 숨기기만 한다(이미지를 다시 받지 않고, 확대·위치도 그대로) -->
      <div v-show="!liveMap" class="static-wrap" data-testid="static-wrap">
        <!-- 지도 한 장마다 한 번만 받고 숨겨 둔다(v-show): 탭을 오가도 이미지를 다시 받지 않는다 -->
        <div v-for="(ver, k) in loaded" v-show="k === curKey" :key="`${k}:${ver}`" class="static-wrap" :data-testid="`static-pane-${k}`">
          <StaticMap v-if="paneSrc(k) && !failedKeys[k]" :src="paneSrc(k)" :overlay="paneOverlay(k)" :focus="k === curKey ? focus : null" :active="k === curKey"
                     :alt="paneAlt(k)" :names="placeNames" :start-title="startTitleOf(k)" :pad-right="fxOpen ? fixPad : 0"
                     @error="failedKeys = { ...failedKeys, [k]: true }" @pick="pickFromMap" />
        </div>
        <p v-if="staticFailed && !mapNote" class="map-note" data-testid="static-fail">
          기본 지도 이미지를 받지 못했어요. [상세 지도 보기]로 볼 수 있어요.</p>
      </div>
      <div v-show="liveMap" ref="mapEl" class="map" />
      <!-- 날짜별 색 범례(여러 날 [전체] 지도): 색 점 + 글자 "{d}일차". 기본·상세 지도 모두에서 보이게 v-show 묶음 밖, 상세 지도(.map) 뒤에 둬 구글 지도 위에 뜬다 -->
      <ul v-if="multi && curKey === 'all'" class="legend" :class="{ live: liveMap }" data-testid="day-legend" aria-hidden="true">
        <li v-for="d in dayCount(state)" :key="d"><span class="lg-dot" :style="{ background: d === 1 ? 'var(--color-route)' : `var(--color-day-${((d - 2) % 6) + 2})` }" />{{ d }}일차</li>
      </ul>
      <!-- 전환 버튼 하나(같은 요소라 전환할 때 파동이 다시 돌지 않고, 결과 지도가 새로 보일 때만 돈다). 기본 지도가 없으면 상세 지도에서는 숨김 -->
      <button v-if="!liveMap || canStatic" type="button" class="map-btn live-btn map-toggle" :class="{ alone: !liveMap && !canStatic }"
              data-testid="map-toggle" @click="toggleMap">{{ liveMap ? "기본 지도 보기" : "상세 지도 보기" }}</button>
      <button v-if="liveMap && liveMoved" type="button" class="map-btn zoom-reset live" data-testid="live-reset"
              @click="renderer?.resetView()">위치 초기화</button>
      <p v-if="mapNote" class="map-note" data-testid="map-note">{{ mapNote }}</p>
     </div>
    </div>
    <!-- 확정 때 숫자 칩이 패널에서 구간 줄로 날아간다(M8). 움직임 줄이기이면 칩 DOM을 아예 만들지 않는다 -->
    <div v-if="fxChips.length" class="fly-layer" aria-hidden="true">
      <span v-for="c in fxChips" :key="c.id" class="fix-chip fly" data-testid="fly-chip"
            :style="{ left: `${c.left}px`, top: `${c.top}px`, transform: c.go ? `translate(${c.dx}px, ${c.dy}px)` : 'none', transitionDelay: `${c.delay}ms` }">{{ c.text }}</span>
    </div>
    <ExampleDialog v-if="!isTextPage" ref="example" @fill="fillExample" />
    <ReportDialog v-if="!isTextPage" ref="report" :api-base="apiBase" :rec-id="state.recId" />
    <ReplaceDialog v-if="!isTextPage" ref="replaceAsk" @choose="onReplaceChoice" />
    <DocDialog v-if="!isTextPage" ref="docDlg" />
  </main>
</template>

<style>
/* 값은 모두 tokens.css(원본 core design-tokens.ts)의 변수. 배치: 데스크톱은 시간표 왼쪽 400px·오른쪽 지도 무대(D-078). */
html, body, #app { margin: 0; height: 100%; font-family: var(--font-family); color: var(--color-ink); background: var(--color-bg); line-height: 1.5; word-break: keep-all; }
[tabindex="-1"]:focus { outline: none; }
a { color: var(--color-route); }
:focus-visible { outline: 3px solid var(--color-ink); outline-offset: 2px; } /* 선택 표시(파랑)와 구분되는 검정 포커스 고리 */
.num { font-variant-numeric: tabular-nums; }
.layout { display: flex; height: 100%; }
.layout.result { position: relative; } /* 보정 패널(비모달)이 지도 무대 위에 얹히는 기준 */
.panel { width: var(--size-panel); flex: none; padding: var(--space-lg) var(--space-xl) var(--space-xxl); box-sizing: border-box; overflow-y: auto; border-right: 1px solid var(--color-line); }
.panel h1 { font-size: var(--font-size-xl); margin: 0 0 var(--space-md); }
.home { color: inherit; text-decoration: none; display: inline-flex; align-items: center; min-height: var(--size-touch); font-weight: 700; font-size: var(--font-size-xl); }
button, input, textarea { font: inherit; color: inherit; }

/* 메인·대기 화면 틀(시안 v5): 머리 · 가운데 열 640px(D-059 ⑥) · 바닥 링크 */
.layout.doc { height: auto; min-height: 100%; } /* 메인·대기는 문서가 스크롤(안쪽 스크롤 막대가 좁은 화면 폭을 먹지 않게) */
.page { flex: 1; display: flex; flex-direction: column; min-height: 100vh; box-sizing: border-box; }
.top { padding: var(--space-lg) var(--space-xxl); }
.page-main { flex: 1; display: flex; justify-content: center; padding: var(--space-xxl) var(--space-xl) calc(var(--space-xxl) * 2); }
.col { width: 100%; max-width: var(--size-col); }
.ft { padding: 0 var(--space-xxl) var(--space-sm); font-size: var(--font-size-sm); display: flex; gap: var(--space-xl); justify-content: center; flex-wrap: wrap; }
.chg { font-size: var(--font-size-xs); margin-left: var(--space-xs); }
.ft a { color: var(--color-muted); display: inline-flex; align-items: center; min-height: var(--size-touch); }

/* 메인: 주인공 = 제목 + 입력칸(D-055) */
.title { font-size: var(--font-size-display); line-height: 1.3; font-weight: 700; margin: var(--space-xl) 0; text-align: center; }
.ask { position: relative; border: 1px solid var(--color-line-input); border-radius: var(--radius-lg); padding: var(--space-md) var(--space-lg) var(--space-xxl); background: var(--color-bg); cursor: text; }
.ask:focus-within { border-color: var(--color-route); box-shadow: inset 0 0 0 1px var(--color-route); }
.ask textarea { display: block; width: 100%; border: 0; outline: 0; resize: none; font-size: var(--font-size-xl); line-height: 1.5; background: transparent; overflow: hidden; padding: 0; min-height: 27px; }
.ask textarea::placeholder { color: var(--color-muted); }
.ask .count { position: absolute; right: var(--space-lg); bottom: var(--space-xs); font-size: var(--font-size-xs); color: var(--color-muted); }
.ask .count.near { color: var(--color-warn); font-weight: 700; }
.presets { display: flex; gap: var(--space-sm); justify-content: center; flex-wrap: wrap; margin-top: var(--space-md); }
.preset { min-height: var(--size-touch); padding: 0 var(--space-lg); border: 1px solid var(--color-line-input); border-radius: var(--radius-pill); background: var(--color-bg); font-size: var(--font-size-md); cursor: pointer; }
.preset:hover { background: var(--color-surface); }
/* 조건 줄(D-054 S1 + D-055): 흰 묶음 상자 하나 + 구분선(D-059 ②) */
.conds { margin-top: var(--space-xxl); }
.conds-h { font-size: var(--font-size-sm); color: var(--color-muted); margin: 0 0 var(--space-sm) var(--space-xs); }
.list { border: 1px solid var(--color-line); border-radius: var(--radius-lg); overflow: hidden; }
.list > * + * { border-top: 1px solid var(--color-line); }
.row { width: 100%; display: flex; align-items: center; gap: var(--space-md); min-height: calc(var(--size-touch) + var(--space-xs)); padding: 0 var(--space-lg); border: 0; background: var(--color-bg); cursor: pointer; text-align: left; }
.row:hover { background: var(--color-surface); }
.row .k { font-size: var(--font-size-md); color: var(--color-muted); min-width: 72px; }
.row .v { flex: 1; text-align: right; font-size: var(--font-size-base); font-weight: 600; }
.row .d { font-size: var(--font-size-xs); color: var(--color-muted); font-weight: 400; }
.row.dflt .v { font-weight: 400; }
.row .chev { color: var(--color-muted); font-size: var(--font-size-lg); line-height: 1; }
/* 열린 질문(D-054 G2 가운데 큰 질문, ① 큰 선택 상자) */
.now { padding: var(--space-xl) var(--space-lg) var(--space-lg); background: var(--color-bg); }
.now h2 { font-size: var(--font-size-xxl); line-height: 1.3; font-weight: 700; margin: 0 0 var(--space-md); text-align: center; }
.now .hint { font-size: var(--font-size-md); color: var(--color-muted); text-align: center; margin: calc(var(--space-sm) * -1) 0 var(--space-md); }
.opts { display: grid; gap: var(--space-sm); }
.opts.two { grid-template-columns: 1fr 1fr; }
.opts.three { grid-template-columns: repeat(3, 1fr); }
.opts.one { grid-template-columns: 1fr; } /* 이동 범위: 설명 한 줄이 들어가게 한 열·폭 전체(375에서도 같음) */
.opt.walk { min-height: var(--size-touch); }
.opt { min-height: calc(var(--size-touch) + var(--space-xl)); border: 1px solid var(--color-line-input); border-radius: var(--radius-lg); background: var(--color-bg); cursor: pointer; padding: var(--space-sm) var(--space-md); text-align: center; }
.opt:hover { background: var(--color-surface); }
.opt .a { display: block; font-size: var(--font-size-xl); font-weight: 600; }
.opt .b { display: block; font-size: var(--font-size-sm); color: var(--color-muted); }
.opt.on { border-color: var(--color-route); box-shadow: inset 0 0 0 1px var(--color-route); background: var(--color-route-soft); }
.opt.on .a::before { content: "✓ "; color: var(--color-route); }
/* 다른 날짜 = 연·월·일 세 칸(메인.md 3절) */
.opt.other { cursor: text; padding-top: var(--space-xxs); padding-bottom: var(--space-xxs); } /* 세 칸을 44px(감사 A14)로 키운 만큼 상자 안 여백을 줄여 상자 높이를 지킴 */
.dseg { display: flex; justify-content: center; align-items: center; gap: var(--space-xxs); }
.dseg input { width: 2.6em; min-height: var(--size-touch); border: 0; border-bottom: 1px solid var(--color-line-input); background: transparent; text-align: center; font-size: var(--font-size-base); padding: 0; }
.dseg input.y { width: 3.8em; }
.dseg input:focus { outline: none; border-bottom: 2px solid var(--color-route); }
.dseg .sep { color: var(--color-muted); }
.derr { display: block; font-size: var(--font-size-xs); color: var(--color-warn); margin-top: var(--space-xxs); }
.derr:empty { display: none; }
/* 더 보기 [제안: 칸 모양] */
.more-panel { padding: var(--space-lg); display: grid; gap: var(--space-lg); }
.field > .lab { display: block; font-size: var(--font-size-md); font-weight: 600; margin-bottom: var(--space-xs); }
.seg { display: flex; flex-wrap: wrap; border: 1px solid var(--color-line-input); border-radius: var(--radius-md); overflow: hidden; width: fit-content; max-width: 100%; }
.seg button { min-height: var(--size-touch); padding: 0 var(--space-lg); border: 0; background: var(--color-bg); font-size: var(--font-size-md); cursor: pointer; }
.seg button + button { border-left: 1px solid var(--color-line-input); }
.seg button:hover { background: var(--color-surface); }
.seg button[aria-pressed="true"] { background: var(--color-route-soft); color: var(--color-route-ink); font-weight: 700; box-shadow: inset 0 -3px 0 var(--color-route); }
/* 주 버튼(D-048 ④ 폭 전체, 다른 화면의 주 버튼과 같은 진한 색) */
.primary { display: block; width: 100%; margin-top: var(--space-xl); padding: var(--space-lg); background: var(--color-ink); color: var(--color-on-dark); border: 0; border-radius: var(--radius-lg); font-size: var(--font-size-lg); font-weight: 700; cursor: pointer; }
.primary:hover:not(:disabled) { background: var(--color-route-ink); }
.primary:disabled { background: var(--color-disabled-bg); color: var(--color-muted); cursor: default; }
/* [예시 루트 보기](D-066 ④): 칩(알약)과 다른 묶음 상자 모양 한 줄, 시안 v6 Q2 ① */
.excard { display: flex; align-items: center; gap: var(--space-md); width: 100%; margin-top: var(--space-lg); min-height: calc(var(--size-touch) + var(--space-xs)); padding: 0 var(--space-lg); border: 1px solid var(--color-route); border-radius: var(--radius-lg); background: var(--color-route-soft); color: var(--color-route-ink); font-weight: 700; font-size: var(--font-size-base); text-align: left; cursor: pointer; }
.excard:hover { background: var(--color-bg); }
.excard-ico { flex: none; }
.excard-ico line { stroke: var(--color-route); stroke-width: 3; }
.excard-ico circle { fill: var(--color-bg); stroke: var(--color-route); stroke-width: 2.5; }
.excard .go { margin-left: auto; font-size: var(--font-size-lg); }
/* 숨은 사람 확인(D-054 ⑯, D-066 ⑤): 평소 자리 없음. 확인이 필요할 때 위젯, 실패하면 안내가 이 자리(주 버튼 바로 위)에 보인다 */
.turnstile .notice { margin: var(--space-xl) 0 0; }
.ts-widget.shown { margin-top: var(--space-md); } /* 확인 창이 실제로 보일 때만 자리를 띄운다(TurnstileBox.vue shown) */
/* 예시 루트 창(D-054): 결과 타임라인과 같은 칸. D-066 ④ 조건 요약 + 동선 그림 + 한 줄 소개, 좁은 화면은 창 안에서 스크롤 */
dialog.example { border: 0; border-radius: var(--radius-lg); padding: var(--space-xl) var(--space-xxl); max-width: 480px; width: calc(100% - 32px); max-height: calc(100% - 32px); overflow-y: auto; box-sizing: border-box; box-shadow: 0 8px 32px var(--color-shadow); }
dialog.example .exmap { height: 180px; border: 1px solid var(--color-line); border-radius: var(--radius-md); overflow: hidden; margin: 0 0 var(--space-md); }
dialog.example .exmap svg { display: block; width: 100%; height: 100%; background: var(--color-map-bg); }
.exmap .street { stroke: var(--color-line); stroke-width: 6; stroke-linecap: round; }
.exmap .river { fill: none; stroke: var(--color-route-soft); stroke-width: 10; }
.exmap .path { fill: none; stroke: var(--color-route); stroke-width: 4; stroke-linejoin: round; stroke-linecap: round; }
.exmap .pin circle { fill: var(--color-bg); stroke: var(--color-route); stroke-width: 3; }
.exmap .pin text { fill: var(--color-route); font-size: 11px; font-weight: 800; }
.exmap .start rect { fill: var(--color-ink); }
.exmap .start text { fill: var(--color-on-dark); font-size: 10px; font-weight: 800; }
dialog.example::backdrop { background: var(--color-shadow); }
dialog.example h2 { font-size: var(--font-size-xl); margin: 0 0 var(--space-xxs); }
dialog.example .sub { font-size: var(--font-size-sm); color: var(--color-muted); margin: 0 0 var(--space-md); }
dialog.example .leg { min-height: 32px; }
dialog.example .intro { display: block; margin-top: var(--space-xxs); }
dialog.example .row2 { display: flex; gap: var(--space-sm); margin-top: var(--space-lg); }
dialog.example .row2 button { flex: 1; }
/* L7 장소 신고 창(시안 v2-11): 넓은 화면은 예시 창과 같은 가운데 창, 좁은 화면은 아래에서 올라오는 시트(아래 미디어 쿼리) */
dialog.report { border: 0; border-radius: var(--radius-lg); padding: var(--space-xl) var(--space-xxl); max-width: 440px; width: calc(100% - 32px); box-sizing: border-box; box-shadow: 0 8px 32px var(--color-shadow); }
dialog.report::backdrop { background: var(--color-shadow); }
dialog.report h2 { font-size: var(--font-size-xl); margin: 0 0 var(--space-xxs); }
dialog.report .sub { font-size: var(--font-size-md); color: var(--color-muted); margin: 0; }
dialog.report fieldset { border: 0; margin: 0; padding: 0; }
dialog.report legend { font-size: var(--font-size-lg); font-weight: 700; padding: 0; margin-bottom: var(--space-xs); }
dialog.report .radio { display: flex; align-items: center; gap: var(--space-sm); min-height: var(--size-touch); font-size: var(--font-size-base); border-bottom: 1px solid var(--color-line); cursor: pointer; }
dialog.report .radio input { width: 20px; height: 20px; margin: 0; accent-color: var(--color-ink); flex: none; }
dialog.report .row2 { display: flex; gap: var(--space-sm); margin-top: var(--space-lg); }
dialog.report .row2 button { flex: 1; }
dialog.report .status { margin: var(--space-sm) 0 0; font-size: var(--font-size-md); }
dialog.report .note-field { margin-top: var(--space-md); }
dialog.report .note-field label { display: block; font-size: var(--font-size-md); font-weight: 600; margin-bottom: var(--space-xxs); }
dialog.report .note-field textarea { display: block; width: 100%; box-sizing: border-box; min-height: 88px; resize: vertical; padding: var(--space-sm); border: 1px solid var(--color-line-strong); border-radius: var(--radius-md); font: inherit; font-size: var(--font-size-base); color: var(--color-ink); background: var(--color-bg); }
dialog.report .note-hint { display: flex; justify-content: space-between; gap: var(--space-sm); margin: var(--space-xxs) 0 0; font-size: var(--font-size-xs); color: var(--color-muted); }
dialog.report .note-hint .count { flex: none; font-variant-numeric: tabular-nums; }
/* 출처·방침·약관 팝업(DocDialog, 2026-12-09 민규): 화면 가운데·둥근 모서리·바깥 어둡게. 비율은 --doc-ratio(가로 / 세로) 하나만 바꾸면 되고,
   크기는 가로 90%·세로 85%·960px 중 작은 쪽에 맞춰 화면을 가득 채우지 않는다. 본문만 창 안에서 스크롤 */
dialog.doc { --doc-ratio: 4 / 3; border: 0; border-radius: var(--radius-lg); padding: 0; box-sizing: border-box; aspect-ratio: var(--doc-ratio); width: min(90vw, 960px, calc(85vh * var(--doc-ratio))); width: min(90vw, 960px, calc(85dvh * var(--doc-ratio))); max-width: none; max-height: none; overflow: hidden; box-shadow: 0 8px 32px var(--color-shadow); }
@media (orientation: portrait) { dialog.doc { --doc-ratio: 3 / 4; } } /* 휴대폰 세로 화면은 세운 비율(민규 2026-12-09 "3:4") */
dialog.doc::backdrop { background: var(--color-shadow); }
dialog.doc .doc-in { display: grid; grid-template-rows: auto minmax(0, 1fr); height: 100%; }
dialog.doc .doc-x { justify-self: end; width: var(--size-touch); height: var(--size-touch); margin: var(--space-xs) var(--space-xs) 0 0; border: 0; border-radius: 50%; background: transparent; color: var(--color-ink); font: inherit; font-size: var(--font-size-lg); cursor: pointer; }
dialog.doc .doc-x:hover { background: var(--color-surface); }
dialog.doc .doc-body { overflow-y: auto; padding: 0 var(--space-xxl) var(--space-xl); }

/* 버튼 묶음(D-048 ⑪ GOV.UK): 주 버튼 진한 색, 보조 버튼 회색. 누르면 1px 내려감, 비활성은 회색 글자 */
.btns { display: flex; gap: var(--space-sm); margin-top: var(--space-lg); flex-wrap: wrap; }
.btn1, .btn2 { min-height: var(--size-touch); padding: 0 var(--space-lg); border-radius: var(--radius-md); font: inherit; font-size: var(--font-size-md); cursor: pointer; }
.btn1 { background: var(--color-ink); color: var(--color-on-dark); border: 1px solid var(--color-ink); font-weight: 700; }
.btn1:hover:not(:disabled) { background: var(--color-route-ink); border-color: var(--color-route-ink); }
.btn2 { background: var(--color-surface); color: var(--color-ink); border: 1px solid var(--color-line); }
.btn2:hover:not(:disabled) { background: var(--color-disabled-bg); border-color: var(--color-line-strong); }
/* 누름 모양 하나(감사 A26): 모든 버튼이 1px 내려감. transform을 쓰는 버튼(가운데 맞춤 [상세 지도 보기]·[위치 초기화])과 겹치지 않게 translate 속성으로 */
:is(.btn1, .btn2, .primary, .preset, .opt:not(.other), .row, .excard, .seg button, .relax-btn, .vote-btn, .map-btn, .zoom-ctl button, .fb-close):active:not(:disabled):not([aria-disabled="true"]) { translate: 0 1px; }
/* 글 링크형 버튼·링크는 호버 때 밑줄을 굵게(같은 종류가 같게 반응, 감사 A26) */
:is(.act, .linklike, .leg .what a, .src, .footer a, .ft a, .back):hover:not(:disabled) { text-decoration-thickness: 2px; }
.btn1:disabled, .btn2:disabled { background: var(--color-disabled-bg); color: var(--color-muted); border-color: var(--color-disabled-bg); cursor: default; }
.linklike { display: inline-flex; align-items: center; min-height: var(--size-touch); border: 0; background: none; padding: 0; color: var(--color-route); cursor: pointer; font: inherit; text-decoration: underline; }
.note { font-size: var(--font-size-xs); color: var(--color-muted); margin: var(--space-sm) 0 0; }
.status { color: var(--color-muted); }
.status.error { color: var(--color-err); font-weight: 600; }

/* 결과 화면: 위는 스크롤, 아래 버튼 띠 고정(D-059 ④) */
.layout.result .panel { display: flex; flex-direction: column; padding: 0; overflow: hidden; }
.layout.result .result { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.panel-scroll { flex: 1; position: relative; /* 안의 .sr(absolute)가 스크롤 칸에 잘리게 하는 위치 기준. 없으면 문서 전체가 스크롤됨(감사 A1) */ overflow-y: auto; padding: var(--space-sm) var(--space-xl) var(--space-xl); min-height: 0; }
.actbar { flex: none; position: relative; z-index: 2; border-top: 1px solid var(--color-line); padding: var(--space-md) var(--space-xl); background: var(--color-bg); }
.actbar .btns { margin: 0; }
.actbar .turnstile .notice { margin: 0 0 var(--space-sm); }
.actbar .ts-widget.shown { margin: 0 0 var(--space-sm); }
.route-head { font-size: var(--font-size-xl); font-weight: 700; margin: var(--space-xs) 0 0; }
.route-cond { font-size: var(--font-size-sm); color: var(--color-muted); margin: var(--space-xxs) 0 var(--space-md); }
/* D-080 입력 문장 반영 단서: 조건 요약 바로 아래 정적 배지(버튼처럼 보이지 않게 테두리·커서·호버 없음) */
.note-tags { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-xs); margin: calc(var(--space-xs) - var(--space-md)) 0 var(--space-md); }
.note-tags-label { font-size: var(--font-size-xs); color: var(--color-muted); white-space: nowrap; }
.note-tag-list { display: flex; flex-wrap: wrap; gap: var(--space-xs); margin: 0; padding: 0; list-style: none; min-width: 0; }
.note-tag { min-width: 0; padding: var(--space-xxs) var(--space-sm); border-radius: var(--radius-pill); background: var(--color-route-soft); color: var(--color-route-ink); font-size: var(--font-size-xs); overflow-wrap: anywhere; }
.waiting .route-head { font-size: var(--font-size-xxl); margin: var(--space-xl) 0 var(--space-lg); }

/* 세로 순서표(D-048 ⑦⑧ NAVITIME·Citymapper): 노선 칸(정거장 원·선) · 내용. 시각 칸은 없음(D-071 ⑩) */
.tl { list-style: none; margin: 0; padding: 0; }
.tl .stop, .tl .leg { display: grid; grid-template-columns: var(--size-rail) 1fr; gap: 0 var(--space-sm); padding: 0 var(--space-xs); border-radius: var(--radius-md); }
.rail { position: relative; display: flex; justify-content: center; align-self: stretch; }
/* 장소 안(머무는 동안)의 선은 가는 회색, 이동 구간은 굵은 색 선 조각(구글 길찾기처럼 장소와 이동을 모양으로 나눔) */
.stop .rail::after { content: ""; position: absolute; top: var(--size-rail); bottom: 0; left: 50%; width: var(--space-xxs); margin-left: calc(var(--space-xxs) / -2); background: var(--color-line-input); }
.stop .rail.end::after { display: none; }
.stopno { position: relative; z-index: 1; box-sizing: border-box; width: var(--size-rail); height: var(--size-rail); border-radius: 50%; background: var(--color-bg); border: 3px solid var(--color-route); color: var(--color-route); font-weight: 800; font-size: var(--font-size-sm); display: flex; align-items: center; justify-content: center; }
.stopno.startno { border-radius: var(--radius-sm); width: auto; padding: 0 var(--space-xxs); white-space: nowrap; background: var(--color-ink); border-color: var(--color-ink); color: var(--color-on-dark); font-size: var(--font-size-xs); }
.stop .body { padding-bottom: var(--space-md); min-width: 0; }
.pname { font-weight: 700; font-size: var(--font-size-lg); line-height: 1.3; }
/* 카드 고르기 버튼(감사 A9): 보이는 모양은 이름·이동 글 그대로, 키보드·화면 읽기용 이름과 aria-pressed만 더함 */
.pick { border: 0; background: none; padding: 0; text-align: left; cursor: pointer; }
.pname.pick { display: block; width: 100%; }
.pname small { font-weight: 400; color: var(--color-muted); font-size: var(--font-size-xs); margin-left: var(--space-xs); }
.leg { min-height: var(--size-touch); }
.leg .line { justify-self: center; width: var(--size-line); margin: var(--space-xs) 0; border-radius: var(--radius-pill); background: var(--color-route); }
.leg.est .line { background: repeating-linear-gradient(var(--color-est) 0 6px, transparent 6px 11px); }
.leg .what { font-size: var(--font-size-sm); color: var(--color-muted); align-self: center; display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--space-sm); }
.leg .what a { display: inline-flex; align-items: center; justify-content: center; min-height: var(--size-touch); min-width: var(--size-touch); } /* 감사 A10·A12: 모든 기기 44px */
.leg.est .what { color: var(--color-est-text); }
.meta { font-size: var(--font-size-xs); color: var(--color-muted); margin-top: var(--space-xxs); }
.intro { margin: var(--space-xs) 0 0; font-size: var(--font-size-md); color: var(--color-muted); }
.src { display: flex; align-items: center; width: fit-content; min-height: var(--size-touch); font-size: var(--font-size-xs); color: var(--color-muted); }
.acts { display: flex; flex-wrap: wrap; gap: 0 var(--space-md); margin-top: var(--space-xs); }
.act { display: inline-flex; align-items: center; min-height: var(--size-touch); white-space: nowrap; padding: 0; border: 0; background: none; font: inherit; font-size: var(--font-size-sm); color: var(--color-route); text-decoration: underline; cursor: pointer; }
/* D-080 ②: 마우스 기기(데스크톱)만 카드 링크 세로 높이·줄 간격을 줄인다. 터치 기기는 위의 44px 그대로 */
@media (pointer: fine) {
  .acts { gap: var(--space-xxs) var(--space-md); }
  .act { min-height: 24px; line-height: 1.4; }
}
.act:disabled { color: var(--color-muted); cursor: default; }
/* 카드 상태(D-052 넘겨받음): 호버 = 회색 바탕, 선택 = 파란 테두리 + 정거장 원 채움·선 굵게, 바꾼 곳 = 옅은 파랑 바탕 */
[data-focus] { cursor: pointer; }
.tl [data-focus]:hover { background: var(--color-surface); }
.tl .changed, .tl .changed:hover { background: var(--color-route-soft); }
.tl .selected { box-shadow: inset 0 0 0 2px var(--color-route); }
/* L7 의견: 별점(StarRating) + [제출하기](보조 버튼 모양). 제출 뒤 감사 문구가 아래에서 올라와 2초 머물고 내려간다 */
.rate-row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-xs) var(--space-sm); }
.vote-btn { min-height: var(--size-touch); padding: 0 var(--space-lg); border: 1px solid var(--color-line-input); border-radius: var(--radius-md); background: var(--color-bg); color: var(--color-ink); font: inherit; font-size: var(--font-size-md); cursor: pointer; }
.vote-btn:hover:not(:disabled) { background: var(--color-surface); }
.vote-btn:disabled, .vote-btn[aria-disabled="true"] { color: var(--color-muted); cursor: default; }
.fb-prompt:has(.thanks) { overflow: hidden; }
.thanks { margin: 0; font-size: var(--font-size-md); font-weight: 700; color: var(--color-route-ink); animation: thanks-up 300ms ease-out both; }
.thanks.leaving { animation: thanks-down 300ms ease-in both; }
@keyframes thanks-up { from { transform: translateY(100%); opacity: 0; } to { transform: none; opacity: 1; } }
@keyframes thanks-down { from { transform: none; opacity: 1; } to { transform: translateY(100%); opacity: 0; } }
/* 첫 결과 뒤 묻기 창: 아래 고정 띠 맨 위에 들어가 결과를 가리지 않는다(띠가 커지고 위 스크롤 칸이 그만큼 줄어든다).
   첫 줄 질문 · 닫기, 둘째 줄 별 5개(240px) · [제출하기]. 제출하면 감사 문구 한 줄이 됐다가 사라진다 */
.fb-prompt { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-xs) var(--space-sm); margin: 0 0 var(--space-sm); padding: var(--space-xs) 0 var(--space-xs) var(--space-md); border: 1px solid var(--color-line); border-radius: var(--radius-md); background: var(--color-surface); }
.fb-q { flex: 1 1 auto; margin: 0; font-size: var(--font-size-md); font-weight: 700; }
.fb-prompt .vote-btn { padding: 0 var(--space-md); }
.fb-prompt .rate-row { flex-basis: 100%; column-gap: var(--space-xs); } /* 375px: 별 240 + 버튼이 한 줄에 들어가게 */
.fb-prompt .thanks { padding: var(--space-sm) 0; }
.fb-err { flex-basis: 100%; margin: 0; font-size: var(--font-size-sm); color: var(--color-err); font-weight: 600; }
.fb-close { width: var(--size-touch); height: var(--size-touch); border: 0; background: none; color: var(--color-muted); font-size: var(--font-size-lg); cursor: pointer; border-radius: var(--radius-md); }
.fb-close:hover { color: var(--color-ink); }
.fb-text { flex-basis: 100%; box-sizing: border-box; margin-right: var(--space-md); min-height: 4.5em; padding: var(--space-xs) var(--space-sm); border: 1px solid var(--color-line-input); border-radius: var(--radius-md); font: inherit; font-size: var(--font-size-md); color: var(--color-ink); background: var(--color-bg); resize: vertical; }
.fb-count { flex: 1 1 auto; font-size: var(--font-size-sm); color: var(--color-muted); }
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
.notice-list { margin: 0; padding-left: var(--space-lg); }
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
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.steps { display: flex; gap: var(--space-sm); list-style: none; margin: 0 0 var(--space-lg); padding: 0; }
.step { flex: 1; border-top: var(--size-line) solid var(--color-line); padding-top: var(--space-sm); font-size: var(--font-size-sm); line-height: 1.35; color: var(--color-muted); display: flex; gap: var(--space-xs); align-items: flex-start; }
.step.done { border-color: var(--color-ink); color: var(--color-ink); }
.step.now { border-color: var(--color-route); color: var(--color-route); font-weight: 700; }
.step.halt { border-color: var(--color-err); color: var(--color-err); font-weight: 700; }
.dot { margin-top: var(--space-xxs); width: var(--space-md); height: var(--space-md); border-radius: 50%; border: 2px solid currentColor; box-sizing: border-box; flex: none; }
.step.done .dot { background: currentColor; }
.step.now .dot { background: linear-gradient(90deg, currentColor 50%, transparent 50%); }
.step.halt .dot { background: currentColor; }
.waiting .status { font-size: var(--font-size-md); margin: 0 0 var(--space-md); }
/* 하나씩 도착하는 목록: 결과 타임라인과 같은 노선도형 번호 원. 도착 표시는 위치 이동 없이 바탕색만(모션.md M1) */
.arr { list-style: none; margin: 0; padding: 0; }
.arr li { display: grid; grid-template-columns: var(--size-rail) 1fr; gap: var(--space-md); padding: var(--space-md) 0; border-bottom: 1px solid var(--color-line); animation: arrive .25s ease-out; }
.arr li.wait .stopno { border-color: var(--color-disabled-bg); color: transparent; }
.arr .sk { display: block; height: var(--space-md); margin-top: var(--space-sm); border-radius: var(--radius-sm); background: var(--color-disabled-bg); }
.arr .grow { min-width: 0; }
@keyframes arrive { from { background: var(--color-route-soft); } to { background: transparent; } }
.removed { margin: var(--space-xs) 0 0; padding-left: var(--space-lg); font-size: var(--font-size-md); }

/* 출처 페이지(시안 v2 1번) */
.attributions { font-size: var(--font-size-md); line-height: 1.6; }
.attributions h2 { font-size: var(--font-size-xl); margin: 0 0 var(--space-sm); }
.attributions h3 { font-size: var(--font-size-lg); margin: var(--space-xl) 0 var(--space-xs); }
.attributions ul { padding-left: var(--space-lg); margin: var(--space-xs) 0; }
.back { display: inline-flex; align-items: center; min-height: var(--size-touch); font-size: var(--font-size-md); }
.notice-txt { background: var(--color-surface); padding: var(--space-sm) var(--space-md); border-radius: var(--radius-md); font-size: var(--font-size-xs); }
.notice-txt p { margin: var(--space-xxs) 0; }
.sources { color: var(--color-muted); line-height: 1.5; } /* 결과 바닥 줄 안(링크 뒤에 이어짐), 글자 크기는 .footer */
.footer .sources a { display: inline; } /* 문장 속 링크라 44px 대상 아님(접근성.md 1절) */
.footer { margin-top: var(--space-lg); font-size: var(--font-size-xs); }
.footer a { display: inline-flex; align-items: center; min-height: var(--size-touch); } /* 메인·대기 바닥(.ft a)과 같게(감사 A13) */
/* 방침·약관(L5): 출처 페이지 모양 + 표. 표는 좁은 화면에서 표 안에서만 가로로 밀린다. */
.table-wrap { overflow-x: auto; margin: var(--space-xs) 0; }
.legal table { border-collapse: collapse; font-size: var(--font-size-sm); line-height: 1.5; min-width: 100%; }
.legal th, .legal td { border: 1px solid var(--color-line); padding: var(--space-xxs) var(--space-xs); text-align: left; vertical-align: top; min-width: 6em; }
.legal th { background: var(--color-surface); white-space: nowrap; }
.panel.wide { width: 100%; max-width: 760px; margin: 0 auto; border: 0; }

/* 지도 칸(D-044·D-049·D-052): 정적 이미지 + SVG 핀·선, 라이브 지도는 [상세 지도 보기] 뒤 */
/* 지도 무대(D-078): 줄 = 머리(브랜드) · 지도 · 아래 띠(728×90 배너 자리), 열 = 지도 · 오른쪽 세로 칸(300px 광고 자리).
   빈 자리는 요소 없이 격자 칸만 잡아 둔다(지금은 흰 여백). 나중에 넣어도 지도 크기가 바뀌지 않게 */
.stage { flex: 1; min-width: 0; display: grid; grid-template-columns: minmax(0, 1fr) var(--size-ad-side);
  grid-template-rows: var(--size-touch) minmax(0, 1fr) var(--size-ad-banner); gap: var(--space-lg) var(--space-xxl); padding: var(--space-md) var(--space-xxl) var(--space-xxl); box-sizing: border-box; }
.stage-top { grid-column: 1 / -1; display: flex; justify-content: flex-end; align-items: center; }
.result > .panel-scroll > .home { display: none; } /* 데스크톱 브랜드는 무대 오른쪽 위 하나만(좁은 화면은 시간표 위 그대로) */
.map-wrap { position: relative; overflow: hidden; /* 버튼 파동이 칸 밖으로 나가 가로 스크롤을 만들지 않게 */ border-radius: var(--radius-lg); background: var(--color-map-bg); }
.map { position: absolute; inset: 0; }
.static-map { position: absolute; inset: 0; overflow: hidden; background: var(--color-map-bg); touch-action: none; cursor: grab; user-select: none; }
.static-map:active { cursor: grabbing; }
.static-layer { position: absolute; inset: 0; transform-origin: 0 0; }
.static-layer img, .static-layer svg { position: absolute; pointer-events: none; } /* 크기·자리는 StaticMap이 칸 cover로 정함(칸 전체를 채우고 넘치는 쪽은 잘림) */
.static-layer text { font-family: var(--font-family); }
.static-wrap { display: contents; } /* 상자 없이 숨기기(v-show)만 하는 묶음 */
/* [전체] 지도 날짜별 색 범례(여러 날): 색 점 + "{d}일차". 왼쪽 위·폭 제한(상세 지도에서는 구글 기본 컨트롤 아래), 가운데 위 [위치 초기화]와 겹치지 않게. pointer-events: none = 지도 끌기·누르기를 막지 않는다 */
.legend { position: absolute; z-index: 1; left: var(--space-md); top: var(--space-md); max-width: 60%; display: flex; flex-wrap: wrap; gap: var(--space-xxs) var(--space-md); margin: 0; padding: var(--space-xs) var(--space-sm); list-style: none; background: var(--color-scrim); border-radius: var(--radius-md); font-size: var(--font-size-xs); pointer-events: none; }
.legend.live { top: calc(var(--space-md) + var(--size-touch) + var(--space-xs)); } /* 상세 지도: 구글 기본 컨트롤(왼쪽 위 지도 유형 줄) 아래로 */
.lg-dot { display: inline-block; width: var(--space-sm); height: var(--space-sm); margin-right: var(--space-xs); border-radius: 50%; }
/* 번호 핀 버튼: 투명 44px 누름 영역만 포인터를 받고(SVG는 pointer-events: none), 초점은 검은 고리(D-052 선택 파랑과 구분) */
.static-layer .pin-btn { pointer-events: all; cursor: pointer; }
.pin-btn:focus { outline: none; }
.pin-ring { visibility: hidden; }
.pin-btn:focus-visible .pin-ring { visibility: visible; }
/* 지도 전환 버튼 파동(M6): 결과 지도가 보일 때 버튼 높이 절반 바깥의 빨간 테두리가 버튼 테두리로 줄어들며 사라짐 × 2회 */
.map-toggle::after { content: ""; position: absolute; inset: 0; border: 2px solid var(--color-err); border-radius: var(--radius-md); opacity: 0; pointer-events: none;
  animation: map-pulse 900ms ease-out 400ms 2 both; }
@keyframes map-pulse {
  from { inset: calc(var(--size-touch) / -2); border-radius: calc(var(--radius-md) + var(--size-touch) / 2); opacity: 0; }
  20% { opacity: 1; }
  to { inset: -1px; border-radius: var(--radius-md); opacity: 0; }
}
.map-btn { min-height: var(--size-touch); padding: 0 var(--space-md); border: 1px solid var(--color-line); border-radius: var(--radius-md); background: var(--color-bg); color: var(--color-ink); font: inherit; font-size: var(--font-size-md); box-shadow: 0 1px 4px var(--color-shadow); cursor: pointer; }
.map-btn:hover { background: var(--color-surface); }
.zoom-ctl { position: absolute; left: var(--space-md); bottom: var(--space-xxl); display: flex; flex-direction: column; box-shadow: 0 1px 4px var(--color-shadow); border-radius: var(--radius-md); overflow: hidden; }
.zoom-ctl button { width: var(--size-touch); height: var(--size-touch); border: 0; background: var(--color-bg); color: var(--color-ink); font-size: var(--font-size-xl); cursor: pointer; }
.zoom-ctl button:hover:not(:disabled) { background: var(--color-surface); }
.zoom-ctl button:disabled { background: var(--color-disabled-bg); color: var(--color-muted); cursor: default; }
.zoom-ctl button + button { border-top: 1px solid var(--color-line); }
.zoom-reset { position: absolute; right: var(--space-md); top: var(--space-md); }
.zoom-reset.live { right: auto; left: 50%; transform: translateX(-50%); }
.live-btn { position: absolute; right: var(--space-xxl); bottom: var(--space-xxl); } /* 오른쪽·아래 24px: 22px 바깥에서 시작하는 파동이 칸 안에 다 보임 */
.live-btn.alone { right: 50%; bottom: 50%; transform: translate(50%, 50%); }
.map-note { position: absolute; top: var(--space-md); left: var(--space-md); margin: 0; padding: var(--space-xs) var(--space-md); background: var(--color-scrim); border-radius: var(--radius-sm); font-size: var(--font-size-sm); }

/* 보정 패널이 열려 있는 동안 지도 오른쪽 버튼은 패널 왼쪽 가장자리 안으로(가려지지 않게, 결과.md 5-1-5). 폭은 패널과 같은 계산 */
.layout.fix-open { --fix-w: min(var(--size-panel), calc(100vw - var(--size-panel) - var(--space-xxl) * 3 - var(--size-ad-side))); }
@media (max-width: 1100px) { .layout.fix-open { --fix-w: min(var(--size-panel), calc(100vw - var(--size-panel) - var(--space-xxl) * 2)); } }
.layout.fix-open .live-btn:not(.alone) { right: calc(var(--fix-w) + var(--space-md)); }
.layout.fix-open .zoom-reset:not(.live) { right: calc(var(--fix-w) + var(--space-md)); }
/* 날아가는 숫자 칩(M8): 패널에서 구간 줄 값 칸까지 곧게(motion.fly · flyEasing, 칩 둘은 80ms 간격) */
.fly-layer { position: fixed; inset: 0; z-index: 10; pointer-events: none; }
.fix-chip.fly { position: fixed; padding: 0 var(--space-sm); border-radius: var(--radius-pill); background: var(--color-route); color: var(--color-on-dark); font-size: var(--font-size-sm); font-weight: 700; white-space: nowrap;
  transition: transform var(--motion-fly) var(--motion-fly-easing); }
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
/* 중간 폭: 오른쪽 세로 칸을 접어 지도를 넓힘(아래 띠는 유지) */
@media (max-width: 1100px) { .stage { grid-template-columns: minmax(0, 1fr); } }
/* 좁은 화면: 메인·대기는 한 열(제목 22px), 결과는 지도 위(45%)·시간표 아래, 버튼 띠는 아래에 붙음 */
@media (max-width: 640px) {
  .layout { flex-direction: column; }
  .stage { display: block; flex: none; height: min(45%, 320px); padding: 0; order: -1; } /* 지금처럼 지도 위·꽉 참. 높이는 시간표 칸을 넓힘(감사 A5: 375×812에서 360px 이상, 명세 결과.md 3절 시안 320px) */
  .stage-top { display: none; }
  .result > .panel-scroll > .home { display: inline-flex; }
  .map-wrap { height: 100%; border-radius: 0; }
  .panel { width: 100%; flex: 1; min-height: 0; padding: var(--space-lg); border-right: 0; border-top: 1px solid var(--color-line); }
  .panel.wide { border-top: 0; }
  .panel-scroll { padding: var(--space-sm) var(--space-lg) var(--space-lg); }
  .actbar { padding: var(--space-md) var(--space-lg); }
  .top { padding: var(--space-md) var(--space-lg); }
  .page-main { padding: 0 var(--space-lg) var(--space-xxl); }
  .title { font-size: var(--font-size-xxl); margin: var(--space-sm) 0 var(--space-md); }
  .opt { padding: var(--space-sm) var(--space-xs); }
  .opt .a { font-size: var(--font-size-lg); }
  .row .k { min-width: 0; }
  .seg button { padding: 0 var(--space-md); }
  /* 단계 5개를 한 줄 진행 막대로(감사 A27: 2·2·1로 접혀 하나가 혼자 남던 것). 단계 이름은 화면 읽기용으로 남기고,
     지금 단계 이름은 바로 아래 상태 줄("{단계}… N곳 도착")이 글로 보인다 */
  .steps { gap: var(--space-xs); }
  .step { padding-top: 0; }
  .step .dot { display: none; }
  .step > span:last-child { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  /* 멈추면 상태 줄 대신 오류 상자가 나오므로, 멈춘 단계 이름만은 색 말고 글로도 보이게(1.4.1) */
  .step.halt > span:last-child { position: static; width: auto; height: auto; overflow: visible; clip: auto; white-space: normal; }
  dialog.example { padding: var(--space-lg); }
  dialog.example .exmap { height: 150px; }
  dialog.example .row2 { flex-direction: column; } /* 375에서 [이 조건으로 채우기]가 두 줄로 꺾이지 않게 세로로 쌓음(감사 A28) */
  dialog.doc .doc-body { padding: 0 var(--space-lg) var(--space-lg); }
  dialog.report { margin: auto 0 0; width: 100%; max-width: none; border-radius: var(--radius-lg) var(--radius-lg) 0 0; padding: var(--space-lg); }
}
</style>
