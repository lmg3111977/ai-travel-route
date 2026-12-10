// @vitest-environment happy-dom
// D-081 지도에서 고른 꼭 갈 곳: 메인 칩 → 요청 본문 → 결과 카드(표식·링크) → 바꾸기 요청 → 저장소에 구글 이름이 남지 않음.
// 구글은 가짜(createPlacePicker 대체), 서버는 가짜 fetch. 실제 구글·서버 호출 없음.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import type { PickedPlace } from "@ai-travel/core";
import App from "../src/App.vue";

const fake = vi.hoisted(() => ({ picked: null as unknown, created: 0 }));
vi.mock("@ai-travel/core", async (orig) => ({
  ...(await orig<typeof import("@ai-travel/core")>()),
  createPlacePicker: vi.fn(async () => {
    fake.created++;
    return {
      search: async () => [{ main: "카페 쿠로", secondary: "오사카", pick: async () => fake.picked as PickedPlace }],
      show() {}, clearPin() {}, recenter() {}, endSession() {}, destroy() {},
    };
  }),
}));

const API = "http://api.test";
const CITIES = [{ code: "osaka", name_ko: "오사카", bbox: { min_lat: 34.5, max_lat: 34.8, min_lng: 135.3, max_lng: 135.6 }, start_points: {} }];
const dbPlace = (id: string, name: string, local: string) => ({ type: "place", id, name_ko: name, name_local: local, theme: "sight", lat: 34.67, lng: 135.5,
  badges: [], price_band: null, closed_unknown: false, google_place_id: null });
const customPlace = { type: "place", id: "pl_custom_1", name_ko: "카페 쿠로", name_local: "", theme: "sight", lat: 34.6687, lng: 135.5013,
  badges: [], price_band: null, closed_unknown: true, google_place_id: "ChIJkuro" };
const leg = (from: string, to: string) => ({ from, to, mode: "walk", minutes: 5, meters: 300, polyline: null, estimated: false, maps_url: null });
let done: Record<string, unknown>;
const events = () => [
  { type: "accepted", rec_id: "r1" },
  dbPlace("pl_a", "도톤보리", "道頓堀"), customPlace,
  { type: "route", order: ["pl_a", "pl_custom_1"], legs: [leg("start", "pl_a"), leg("pl_a", "pl_custom_1")], start: { code: "namba", name_ko: "난바", lat: 34.66, lng: 135.5 } },
  { type: "intro", id: "pl_a", text: "소개 A", basis: "template", attribution: null },
  { type: "intro", id: "pl_custom_1", text: "일반 소개 문장", basis: "template", attribution: null },
  { type: "done", rec_id: "r1", fallback: false, ...done },
];
const REPLACED = {
  rec_id: "r1", replaced_id: "pl_a", place: dbPlace("pl_z", "신세카이", "新世界"),
  intro: { type: "intro", id: "pl_z", text: "소개 Z", basis: "template", attribution: null },
  route: { type: "route", order: ["pl_z", "pl_custom_1"], legs: [leg("start", "pl_z"), leg("pl_z", "pl_custom_1")] },
};
let routeBodies: Record<string, any>[];
let replaceBodies: Record<string, any>[];
let wrapper: VueWrapper | undefined;

beforeEach(() => {
  routeBodies = []; replaceBodies = []; done = {}; fake.created = 0;
  fake.picked = { name: "카페 쿠로", lat: 34.6687, lng: 135.5013, google_place_id: "ChIJkuro" };
  sessionStorage.clear(); localStorage.clear();
  vi.stubEnv("VITE_API_BASE_URL", API);
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", "");
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "k");
  vi.stubEnv("VITE_GOOGLE_PICKER_MAP_ID", "m");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === `${API}/api/cities`) return new Response(JSON.stringify(CITIES), { status: 200 });
    if (url === `${API}/api/routes`) {
      routeBodies.push(JSON.parse(init!.body as string));
      return new Response(events().map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join(""), { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    if (url === `${API}/api/routes/replace`) { replaceBodies.push(JSON.parse(init!.body as string)); return new Response(JSON.stringify(REPLACED), { status: 200 }); }
    return new Response("not found", { status: 404 });
  }));
});
afterEach(() => { wrapper?.unmount(); vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

async function ready() {
  wrapper = mount(App, { attachTo: document.body });
  await vi.waitFor(() => expect(wrapper!.get('[data-testid="submit"]').attributes("disabled")).toBeUndefined());
  return wrapper;
}
async function openMust(w: VueWrapper) {
  await w.findAll('[data-testid="cond-row"]').find((x) => x.get(".k").text() === "꼭 갈 곳")!.trigger("click");
}
/** [지도에서 고르기] → 검색 → 제안 → [이 장소 선택] */
async function pickOnMap(w: VueWrapper) {
  await w.get('[data-testid="mv-map-open"]').trigger("click");
  await flushPromises();
  await w.get('[data-testid="pick-input"]').setValue("카페");
  await vi.waitFor(() => expect(w.find('[data-testid="pick-option"]').exists()).toBe(true));
  await w.get('[data-testid="pick-option"]').trigger("click");
  await flushPromises();
  await w.get('[data-testid="pick-select"]').trigger("click");
  await flushPromises();
}
async function submitAndWait(w: VueWrapper) {
  await w.get('[data-testid="submit"]').trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="result"]').exists()).toBe(true));
}

it("지도에서 고르면 핀 칩(화면 읽기 '지도에서 고른 곳')과 출처 한 줄이 생기고, 접힌 줄에도 출처가 붙는다", async () => {
  const w = await ready();
  await openMust(w);
  expect(w.find('[data-testid="pick-dialog"] h2').exists()).toBe(false); // 열기 전에는 창 안 내용도 지도 코드도 없다
  expect(fake.created).toBe(0);
  await pickOnMap(w);
  const chip = w.get('[data-testid="mv-chip"]');
  expect(chip.find('[data-testid="mv-pin"]').attributes("aria-hidden")).toBe("true");
  expect(chip.text()).toContain("카페 쿠로");
  expect(chip.text()).toContain("지도에서 고른 곳");
  expect(chip.get("button").attributes("aria-label")).toBe("카페 쿠로 빼기");
  expect(w.findAll('[data-testid="mv-src"]')).toHaveLength(1);
  expect(w.get('[data-testid="mv-src"]').text()).toBe("Google Maps");
  expect(w.get('[data-testid="mv-status"]').text()).toBe("카페 쿠로, 꼭 갈 곳에 넣었어요. (1/3)");
  expect(document.activeElement).toBe(w.get('[data-testid="mv-map-open"]').element); // 초점은 [지도에서 고르기]로
  await w.findAll('[data-testid="cond-row"]')[2].trigger("click"); // 질문을 옮기면 접힌 줄
  const rowEl = w.findAll('[data-testid="cond-row"]').find((x) => x.get(".k").text() === "꼭 갈 곳")!;
  expect(rowEl.text()).toContain("카페 쿠로");
  expect(rowEl.get(".mv-val-src").text()).toBe("Google Maps");
  expect(rowEl.get(".mv-val-src").attributes("aria-hidden")).toBe("true");
});

it("요청 본문에 custom_must_visit이 들어가고(고르지 않으면 키 없음), 우리 장소 id는 must_visit에 그대로", async () => {
  const w = await ready();
  await submitAndWait(w);
  expect(routeBodies[0]).not.toHaveProperty("custom_must_visit");
  await w.get('[data-testid="back"]').trigger("click");
  await openMust(w);
  await pickOnMap(w);
  await submitAndWait(w);
  expect(routeBodies[1].custom_must_visit).toEqual([{ name: "카페 쿠로", lat: 34.6687, lng: 135.5013, google_place_id: "ChIJkuro" }]);
  expect(routeBodies[1].must_visit).toEqual([]);
});

it("3곳이 차면 [지도에서 고르기]는 aria-disabled이고 눌러도 창이 열리지 않으며 3곳 안내를 읽는다", async () => {
  const w = await ready();
  await openMust(w);
  for (const [i, name] of ["카페 쿠로", "라멘 하나", "공원 모모"].entries()) {
    fake.picked = { name, lat: 34.6 + i / 100, lng: 135.5, google_place_id: `ChIJ${i}` };
    await pickOnMap(w);
  }
  expect(w.findAll('[data-testid="mv-chip"]')).toHaveLength(3);
  const btn = w.get('[data-testid="mv-map-open"]');
  expect(btn.attributes("aria-disabled")).toBe("true");
  expect(btn.attributes("aria-haspopup")).toBe("dialog");
  const before = (w.get('[data-testid="pick-dialog"]').element as HTMLDialogElement).open;
  await btn.trigger("click");
  expect(w.get('[data-testid="mv-status"]').text()).toBe("3곳까지 고를 수 있어요. 더 고르려면 하나를 빼 주세요.");
  expect((w.get('[data-testid="pick-dialog"]').element as HTMLDialogElement).open).toBe(before);
  expect(w.findAll('[data-testid="mv-src"]')).toHaveLength(1); // 칩마다 붙이지 않는다
});

it("검색 결과 0건이면 지도로 고를 수 있다는 보조 한 줄(3곳 차면 숨김)", async () => {
  const w = await ready();
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url.includes("/api/cities") ? new Response(JSON.stringify(CITIES))
    : new Response("[]", { status: 200 })));
  await openMust(w);
  await w.get('[data-testid="mv-input"]').setValue("없는곳");
  await vi.waitFor(() => expect(w.find('[data-testid="mv-map-hint"]').exists()).toBe(true), { timeout: 2000 });
  expect(w.get('[data-testid="mv-map-hint"]').text()).toBe("찾는 곳이 없으면 지도에서 직접 고를 수 있어요.");
});

it("결과 카드: 표식·출처·[구글 지도] 링크(빈 query 없음), 신고 숨김, 일반 카드는 그대로", async () => {
  const w = await ready();
  await openMust(w);
  await pickOnMap(w);
  await submitAndWait(w);
  const cards = w.findAll('[data-testid="place-card"]');
  expect(cards).toHaveLength(2);
  const c = cards[1];
  expect(c.get('[data-testid="custom-mark"]').text()).toBe("지도에서 고른 곳 Google Maps");
  expect(c.text()).toContain("일반 소개 문장");
  const href = c.get('[data-testid="place-map"]').attributes("href")!;
  expect(href).toBe("https://www.google.com/maps/search/?api=1&query=%EC%B9%B4%ED%8E%98%20%EC%BF%A0%EB%A1%9C&query_place_id=ChIJkuro");
  expect(c.find('[data-testid="report"]').exists()).toBe(false);
  expect(c.find("small").exists()).toBe(false); // name_local이 비면 빈 일본어 칸을 그리지 않는다
  expect(c.find('[data-testid="replace"]').exists()).toBe(true); // 바꾸기는 평소와 같다
  expect(cards[0].find('[data-testid="report"]').exists()).toBe(true);
  expect(cards[0].find('[data-testid="custom-mark"]').exists()).toBe(false);
});

it("바꾸기 요청에 루트에 남은 pl_custom_*가 custom_places로 들어가고, 본 장소(sessionStorage)에는 임시 번호가 없다", async () => {
  const w = await ready();
  await openMust(w);
  await pickOnMap(w);
  await submitAndWait(w);
  await w.findAll('[data-testid="replace"]')[0].trigger("click"); // 우리 장소 카드를 바꾼다
  await w.get('[data-testid="replace-dislike"]').trigger("click");
  await vi.waitFor(() => expect(replaceBodies).toHaveLength(1));
  expect(replaceBodies[0].kept_ids).toEqual(["pl_a", "pl_custom_1"]);
  expect(replaceBodies[0].custom_places).toEqual([{ id: "pl_custom_1", name: "카페 쿠로", lat: 34.6687, lng: 135.5013, google_place_id: "ChIJkuro" }]);
  expect(replaceBodies[0].exclude_ids).not.toContain("pl_custom_1");
  await vi.waitFor(() => expect(w.get('[data-testid="replace-status"]').text()).toContain("신세카이"));
  // 바뀐 뒤에도 다음 바꾸기가 custom_places를 다시 보낸다
  await w.findAll('[data-testid="replace"]')[0].trigger("click");
  await w.get('[data-testid="replace-dislike"]').trigger("click");
  await vi.waitFor(() => expect(replaceBodies).toHaveLength(2));
  expect(replaceBodies[1].custom_places).toHaveLength(1);
  expect(replaceBodies[1].exclude_ids.every((id: string) => !id.startsWith("pl_custom_"))).toBe(true);
});

it("구글 이름은 어디에도 보관되지 않는다: sessionStorage·localStorage·주소에 없음", async () => {
  const w = await ready();
  await openMust(w);
  await pickOnMap(w);
  await submitAndWait(w);
  const dump = JSON.stringify({ ...sessionStorage, ...localStorage }) + location.href;
  expect(dump).not.toContain("쿠로");
  expect(dump).not.toContain("pl_custom");
  expect(dump).not.toContain("ChIJkuro");
});

it("범위 밖 알림: 보낸 이름과 같은 글자의 줄은 지도에서 고른 곳 줄이 되고 출처가 붙으며 문장도 바뀐다", async () => {
  done = { must_visit_unmatched: ["카페 쿠로"] };
  const w = await ready();
  await openMust(w);
  await pickOnMap(w);
  await submitAndWait(w);
  const un = w.get('[data-testid="mv-unmatched"]');
  expect(un.get('[data-testid="mv-unmatched-line"]').text()).toBe("'카페 쿠로' — 고른 도시에서 너무 멀어 넣지 못했어요 Google Maps");
  expect(un.findAll(".notice-detail").map((x) => x.text()).slice(1)).toEqual(["꼭 갈 곳 줄의 [지도에서 고르기]로 다른 곳을 고를 수 있어요."]);
});

it("대기 화면에서 임시 장소(name_local이 빈 문자열)의 빈 일본어 칸을 그리지 않는다", async () => {
  const { initialRouteState } = await import("@ai-travel/core");
  const { default: WaitingPanel } = await import("../src/WaitingPanel.vue");
  const state = { ...initialRouteState(), stage: "selecting" as const, places: [customPlace as never, dbPlace("pl_a", "도톤보리", "道頓堀") as never] };
  const w = mount(WaitingPanel, { props: { state, connError: null, refusal: null, form: { range: "city", less_walking: false, duration: "full", days: null, base_city: "auto" } as never,
    excluded: 0, againDisabled: false, halted: false } });
  await vi.waitFor(() => expect(w.findAll("li .pname").length).toBe(2), { timeout: 3000 });
  expect(w.findAll("small[lang='ja']").map((x) => x.text())).toEqual(["道頓堀"]);
  w.unmount();
});
