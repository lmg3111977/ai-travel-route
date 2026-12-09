// @vitest-environment happy-dom
// L4 화면 테스트 최소: 조건 화면 → (가짜 서버 응답) → 결과 화면 한 흐름. 브라우저 없이 happy-dom으로 App 전체를 띄운다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, type VueWrapper } from "@vue/test-utils";
import App from "../src/App.vue";
import StaticMap from "../src/StaticMap.vue";

// 상세 지도(Maps JS)는 가짜 렌더러로 바꾼다. 나머지 core 함수는 진짜를 쓴다.
const maps = vi.hoisted(() => ({ onAuthFailure: undefined as (() => void) | undefined }));
vi.mock("@ai-travel/core", async (orig) => ({
  ...(await orig<typeof import("@ai-travel/core")>()),
  createMapRenderer: vi.fn(async (_el: HTMLElement, opts: { onAuthFailure?: () => void }) => {
    maps.onAuthFailure = opts.onAuthFailure;
    return { addPlace() {}, removePlace() {}, showRoute() {}, focus() {}, resetView() {}, clear() {} };
  }),
}));

const API = "http://api.test";
const CITIES = [{
  code: "osaka", name_ko: "오사카",
  bbox: { min_lat: 34.5, max_lat: 34.8, min_lng: 135.3, max_lng: 135.6 },
  start_points: { namba: { lat: 34.6662, lng: 135.5013 }, umeda: { lat: 34.7025, lng: 135.4959 } },
}];
const place = (id: string, name_ko: string, name_local: string, theme: "sight" | "food") => ({
  type: "place", id, name_ko, name_local, theme, lat: 34.67, lng: 135.5, badges: [], stay_min: 60,
  price_band: null, closed_unknown: false, google_place_id: null,
});
const leg = (from: string, to: string) => ({
  from, to, mode: "walk", minutes: 10, meters: 800, polyline: null, estimated: false, maps_url: null,
});
// 백엔드 가짜 모드가 내는 순서와 같은 SSE 이벤트
const EVENTS = [
  { type: "accepted", rec_id: "r1" },
  { type: "stage", name: "selecting" },
  place("pl_a", "도톤보리", "道頓堀", "sight"),
  place("pl_b", "구로몬 시장", "黒門市場", "food"),
  { type: "route", order: ["pl_a", "pl_b"], legs: [leg("start", "pl_a"), leg("pl_a", "pl_b")],
    timeline: [{ id: "pl_a", arrive: "10:10", depart: "11:10" }, { id: "pl_b", arrive: "11:20", depart: "12:20" }] },
  { type: "intro", id: "pl_a", text: "강을 따라 간판이 늘어선 거리", basis: "template", attribution: null },
  { type: "done", rec_id: "r1", fallback: false },
];

let routeBodies: unknown[];
let wrapper: VueWrapper | undefined;

beforeEach(() => {
  routeBodies = [];
  vi.stubEnv("VITE_API_BASE_URL", API);
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", ""); // 위젯 없이 보낸다(로컬 개발과 같음)
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", ""); // 지도 이미지·Maps JS를 부르지 않는다
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === `${API}/api/cities`) return new Response(JSON.stringify(CITIES), { status: 200 });
    if (url === `${API}/api/routes` && init?.method === "POST") {
      routeBodies.push(JSON.parse(init.body as string));
      const sse = EVENTS.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
      return new Response(sse, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    return new Response("not found", { status: 404 });
  }));
});

afterEach(() => {
  wrapper?.unmount();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it("조건 화면에서 루트 만들기를 누르면 결과 화면에 방문 순서대로 장소가 나온다", async () => {
  wrapper = mount(App, { attachTo: document.body });
  const submit = wrapper.get('[data-testid="submit"]');
  await vi.waitFor(() => expect(submit.attributes("disabled")).toBeUndefined()); // 도시 목록을 받은 뒤 켜진다

  await wrapper.get("form").trigger("submit");
  await vi.waitFor(() => expect(wrapper!.find('[data-testid="result"]').exists()).toBe(true));

  expect(routeBodies).toHaveLength(1);
  expect(routeBodies[0]).toMatchObject({ city: "osaka", start_point: "namba", themes: ["sight", "food"], exclude_ids: [] });
  expect(wrapper.get('[data-testid="status"]').text()).toContain("2곳");
  const cards = wrapper.findAll('[data-testid="place-card"]');
  expect(cards.map((c) => c.get(".pname").text())).toEqual(["도톤보리道頓堀", "구로몬 시장黒門市場"]);
  expect(cards[0].text()).toContain("강을 따라 간판이 늘어선 거리");
  expect(wrapper.findAll('[data-testid="leg"]')).toHaveLength(2);
});

it("결과 화면에 AI 면책 한 줄이 보인다", async () => {
  wrapper = mount(App, { attachTo: document.body });
  const submit = wrapper.get('[data-testid="submit"]');
  await vi.waitFor(() => expect(submit.attributes("disabled")).toBeUndefined());
  await wrapper.get("form").trigger("submit");
  await vi.waitFor(() => expect(wrapper!.find('[data-testid="result"]').exists()).toBe(true));
  expect(wrapper.get('[data-testid="disclaimer"]').text())
    .toBe("추천과 소개는 AI가 만들어 틀릴 수 있어요. 방문 전 영업 여부와 경로를 직접 확인해 주세요.");
});

it("아래쪽에 개인정보처리방침·이용약관 링크가 있다", () => {
  wrapper = mount(App, { attachTo: document.body });
  expect(wrapper.get('[data-testid="privacy-link"]').attributes("href")).toBe("/privacy");
  expect(wrapper.get('[data-testid="terms-link"]').attributes("href")).toBe("/terms");
});

it.each([
  ["/privacy", "개인정보처리방침", ["AI 여행 루트 운영자", "contact@example.com", "Voyage AI", "Anthropic", "국외 이전"]],
  ["/terms", "이용약관", ["AI 여행 루트 운영자", "contact@example.com", "책임의 한계"]],
])("%s 화면이 열리고 핵심 문구가 보인다", async (path, title, words) => {
  history.pushState({}, "", path);
  try {
    wrapper = mount(App, { attachTo: document.body });
    const page = wrapper.get('[data-testid="legal"]');
    expect(page.get("h2").text()).toContain(title);
    for (const w of words) expect(page.text()).toContain(w);
    expect(page.findAll("h3").length).toBeGreaterThan(5); // 조·절 제목이 마크다운에서 나뉘어 나온다
    expect(wrapper.find('[data-testid="condition-form"], form').exists()).toBe(false);
  } finally {
    history.pushState({}, "", "/");
  }
});

it("상세 지도를 연 뒤 구글 인증 실패가 오면 정적 지도와 [상세 지도 보기]로 돌아가고 안내가 보인다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "test-map-id");
  wrapper = mount(App, { attachTo: document.body });
  const submit = wrapper.get('[data-testid="submit"]');
  await vi.waitFor(() => expect(submit.attributes("disabled")).toBeUndefined());
  await wrapper.get("form").trigger("submit");
  await vi.waitFor(() => expect(wrapper!.find('[data-testid="result"]').exists()).toBe(true));

  await wrapper.get('[data-testid="live-map"]').trigger("click");
  await vi.waitFor(() => expect(maps.onAuthFailure).toBeDefined());
  await vi.waitFor(() => expect(wrapper!.find('[data-testid="live-map"]').exists()).toBe(false)); // 상세 지도가 열림
  expect(wrapper.findComponent(StaticMap).exists()).toBe(false);

  maps.onAuthFailure!(); // 구글이 로드가 끝난 뒤 gm_authFailure를 알리는 경우
  await vi.waitFor(() => expect(wrapper!.find('[data-testid="live-map"]').exists()).toBe(true));
  expect(wrapper.findComponent(StaticMap).exists()).toBe(true);
  expect(wrapper.get('[data-testid="map-note"]').text()).toBe("구글 지도 인증 실패(키·허용 주소 확인)");
});
