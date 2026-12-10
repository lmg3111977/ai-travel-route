// @vitest-environment happy-dom
// L4 화면 테스트 최소: 조건 화면 → (가짜 서버 응답) → 결과 화면 한 흐름. 브라우저 없이 happy-dom으로 App 전체를 띄운다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { nextTick } from "vue";
import { createMapRenderer, defaultTripDate } from "@ai-travel/core";
import App from "../src/App.vue";
import StaticMap from "../src/StaticMap.vue";

// 상세 지도(Maps JS)는 가짜 렌더러로 바꾼다. 나머지 core 함수는 진짜를 쓴다.
// draws = 결과를 처음부터 다시 그린 횟수(clear 호출), onPick = 상세 지도 번호 핀을 눌렀을 때 부를 함수
const maps = vi.hoisted(() => ({
  onAuthFailure: undefined as (() => void) | undefined, onPick: undefined as ((id: string) => void) | undefined, draws: 0,
  routes: [] as unknown[][], // showRoute가 받은 [출발 좌표, 출발 이름]
}));
vi.mock("@ai-travel/core", async (orig) => ({
  ...(await orig<typeof import("@ai-travel/core")>()),
  createMapRenderer: vi.fn(async (_el: HTMLElement, opts: { onAuthFailure?: () => void; onPick?: (id: string) => void }) => {
    maps.onAuthFailure = opts.onAuthFailure;
    maps.onPick = opts.onPick;
    return { addPlace() {}, removePlace() {}, showAll() {}, showRoute(_p: unknown, _o: unknown, start: unknown, name: unknown) { maps.routes.push([start, name]); }, focus() {}, resetView() {}, clear() { maps.draws++; } };
  }),
}));

const API = "http://api.test";
const CITIES = [{
  code: "osaka", name_ko: "오사카",
  bbox: { min_lat: 34.5, max_lat: 34.8, min_lng: 135.3, max_lng: 135.6 },
  start_points: { namba: { lat: 34.6662, lng: 135.5013 }, umeda: { lat: 34.7025, lng: 135.4959 } },
}];
const place = (id: string, name_ko: string, name_local: string, theme: "sight" | "food") => ({
  type: "place", id, name_ko, name_local, theme, lat: 34.67, lng: 135.5, badges: [],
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
    start: { code: "namba", name_ko: "난바", lat: 34.6662, lng: 135.5013 } },
  { type: "intro", id: "pl_a", text: "강을 따라 간판이 늘어선 거리", basis: "template", attribution: null },
  { type: "done", rec_id: "r1", fallback: false },
];

let routeBodies: unknown[];
let feedbackBodies: unknown[];
let feedbackStatus: number; // L7 /api/feedback 응답 상태(204 = 저장)
let wrapper: VueWrapper | undefined;
let doneExtra: Record<string, unknown>; // done 이벤트에 덧붙일 필드(P2 relaxed 등)
let routeExtra: Record<string, unknown>; // route 이벤트에 덧붙일 필드(P4 start 바꾸기·없애기)
// P4 장소 검색 가짜 서버: 요청 기록(도시|검색어)과 응답 방식. 기본은 이름에 검색어가 든 곳(검색어 "전체"는 모두)
type SearchItem = { id: string; name_ko: string; name_local: string; theme: "sight" | "food" | "cafe"; area: string | null };
const PLACES: SearchItem[] = [
  { id: "pl_dt", name_ko: "도톤보리", name_local: "道頓堀", theme: "sight", area: "난바" },
  { id: "pl_km", name_ko: "구로몬 시장", name_local: "黒門市場", theme: "food", area: "닛폰바시" },
  { id: "pl_um", name_ko: "우메다 공중정원", name_local: "梅田スカイビル", theme: "sight", area: null },
  { id: "pl_kt", name_ko: "기타하마 레트로", name_local: "北浜レトロ", theme: "cafe", area: "기타하마" },
];
let searchCalls: { city: string; q: string; signal?: AbortSignal | null }[];
let searchHandler: (q: string) => Response | Promise<Response>;
const defaultSearch = (q: string) => new Response(JSON.stringify(
  q === "전체" ? PLACES : PLACES.filter((p) => p.name_ko.includes(q) || p.name_local.includes(q))), { status: 200 });

beforeEach(() => {
  routeBodies = [];
  feedbackBodies = [];
  feedbackStatus = 204;
  doneExtra = {};
  routeExtra = {};
  searchCalls = [];
  searchHandler = defaultSearch;
  sessionStorage.clear();
  vi.stubEnv("VITE_API_BASE_URL", API);
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", ""); // 위젯 없이 보낸다(로컬 개발과 같음)
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", ""); // 지도 이미지·Maps JS를 부르지 않는다
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === `${API}/api/cities`) return new Response(JSON.stringify(CITIES), { status: 200 });
    if (url === `${API}/api/routes` && init?.method === "POST") {
      routeBodies.push(JSON.parse(init.body as string));
      const sse = EVENTS.map((e) => (e.type === "done" ? { ...e, ...doneExtra } : e.type === "route" ? { ...e, ...routeExtra } : e)).map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
      return new Response(sse, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    if (url.startsWith(`${API}/api/places/search?`)) {
      const u = new URL(url);
      searchCalls.push({ city: u.searchParams.get("city")!, q: u.searchParams.get("q")!, signal: init?.signal });
      return searchHandler(u.searchParams.get("q")!);
    }
    if (url === `${API}/api/feedback` && init?.method === "POST") {
      feedbackBodies.push(JSON.parse(init.body as string));
      return feedbackStatus === 204 ? new Response(null, { status: 204 })
        : new Response(JSON.stringify({ type: "error", code: "RATE_LIMITED", hint: "h" }), { status: feedbackStatus });
    }
    return new Response("not found", { status: 404 });
  }));
});

afterEach(() => {
  wrapper?.unmount();
  vi.useRealTimers();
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
  expect(routeBodies[0]).toMatchObject({ city: "osaka", themes: ["sight", "food"], exclude_ids: [], must_visit: [] });
  expect(routeBodies[0]).not.toHaveProperty("start_point"); // P4: 출발점은 서버가 고른다
  expect(wrapper.get('[data-testid="status"]').text()).toContain("2곳");
  const cards = wrapper.findAll('[data-testid="place-card"]');
  // 이름 칸은 카드 고르기 버튼이라 화면 읽기용 " 지도에서 보기"가 붙는다(감사 A9). 보이는 이름만 비교
  expect(cards.map((c) => c.get(".pname").text().replace(c.get(".pname .sr").text(), "").trim())).toEqual(["도톤보리道頓堀", "구로몬 시장黒門市場"]);
  expect(cards[0].text()).toContain("강을 따라 간판이 늘어선 거리");
  expect(wrapper.findAll('[data-testid="leg"]')).toHaveLength(2);
  // P1c(D-071 ⑩): 시각 없는 순서표 — 요청에 출발 시각이 없고, 결과에 도착·출발 시각과 머무는 시간이 없다
  expect(routeBodies[0]).not.toHaveProperty("start_time");
  expect(wrapper.get('[data-testid="result"]').text()).not.toMatch(/\d{1,2}:\d{2}/);
  for (const c of cards) expect(c.text()).not.toMatch(/\d+분/);
});

it("옛 백엔드(P1c 전)가 reason \"time\"으로 뺀 장소도 사유 문구가 비지 않는다(프론트 먼저 배포)", async () => {
  const removed = { type: "place_removed", id: "pl_x", reason: "time" };
  EVENTS.splice(4, 0, place("pl_x", "우메다 공중정원", "梅田スカイビル", "sight"), removed);
  try {
    wrapper = mount(App, { attachTo: document.body });
    const submit = wrapper.get('[data-testid="submit"]');
    await vi.waitFor(() => expect(submit.attributes("disabled")).toBeUndefined());
    await wrapper.get("form").trigger("submit");
    await vi.waitFor(() => expect(wrapper!.find('[data-testid="result"]').exists()).toBe(true));
    expect(wrapper.get('[data-testid="removed"]').text()).toContain("우메다 공중정원 — 루트에서 뺐어요");
  } finally {
    EVENTS.splice(4, 2);
  }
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

// ── 메인페이지(시안 v5, D-054·D-055·D-059) ─────────────────────────────

async function ready() {
  wrapper = mount(App, { attachTo: document.body });
  const submit = wrapper.get('[data-testid="submit"]');
  await vi.waitFor(() => expect(submit.attributes("disabled")).toBeUndefined());
  return wrapper;
}
const rows = (w: VueWrapper) => w.findAll('[data-testid="cond-row"]');
const row = (w: VueWrapper, k: string) => rows(w).find((x) => x.get(".k").text() === k)!;
async function submitAndWait(w: VueWrapper) {
  await w.get('[data-testid="submit"]').trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="result"]').exists()).toBe(true));
}

it("첫 화면: 제목·입력칸이 주인공이고 조건 줄 8개는 기본값으로 접혀 있다", async () => {
  const w = await ready();
  expect(w.get("h1.title").text()).toBe("어떤 하루를 보낼까요?");
  expect(w.get('[data-testid="note"]').element.tagName).toBe("TEXTAREA");
  const r = rows(w);
  expect(r.map((x) => x.get(".k").text())).toEqual(["도시", "여행 날짜", "기간", "꼭 갈 곳", "테마", "이동 범위", "기준 도시", "더 보기"]);
  // 꼭 갈 곳 줄은 값 "없음"이 이미 기본 상태라 "· 기본"을 붙이지 않는다(메인.md T9)
  expect(r.filter((x) => x.get(".k").text() !== "꼭 갈 곳").every((x) => x.text().includes("· 기본"))).toBe(true);
  expect(row(w, "꼭 갈 곳").text()).toBe("꼭 갈 곳없음›");
  expect(r[0].text()).toContain("오사카");
  expect(r.every((x) => x.attributes("aria-expanded") === "false")).toBe(true);
});

it("줄을 눌러 고르면 아직 기본값인 다음 줄이 열린다(꼭 갈 곳 줄은 건너뜀)", async () => {
  const w = await ready();
  await rows(w)[2].trigger("click"); // 기간
  expect(w.get('[data-testid="question"] h2').text()).toBe("얼마나 다니나요?");
  await w.get('[data-testid="opt-half"]').trigger("click");
  expect(w.get('[data-testid="question"] h2').text()).toBe("무엇을 하고 싶나요?");
  const dur = rows(w).find((x) => x.get(".k").text() === "기간")!;
  expect(dur.text()).toContain("반나절");
  expect(dur.text()).not.toContain("· 기본");
});

it("입력칸에서 Enter는 제출하지 않고 [루트 만들기]로 초점만 옮긴다(D-055)", async () => {
  const w = await ready();
  await w.get('[data-testid="note"]').trigger("keydown", { key: "Enter" });
  expect(document.activeElement).toBe(w.get('[data-testid="submit"]').element);
  expect(routeBodies).toHaveLength(0);
});

it("입력 예시 칩은 입력칸만 채운다", async () => {
  const w = await ready();
  await w.findAll('[data-testid="preset"]')[0].trigger("click");
  expect((w.get('[data-testid="note"]').element as HTMLTextAreaElement).value).toBe("친구랑 먹방 위주로");
  expect(routeBodies).toHaveLength(0);
});

it.each([
  ["입력 문장 있고 동행을 안 고름 → null", "가족과 천천히", null, null],
  ["직접 고른 동행은 그대로", "가족과 천천히", "family", "family"],
  ["입력 문장도 동행도 없음 → null(D-062, '혼자'로 채우지 않음)", "", null, null],
])("동행: %s", async (_name, note, pick, expected) => {
  const w = await ready();
  await w.get('[data-testid="note"]').setValue(note);
  if (pick) {
    await row(w, "더 보기").trigger("click");
    await w.get(`[data-testid="companion-${pick}"]`).trigger("click");
  }
  await submitAndWait(w);
  expect((routeBodies[0] as Record<string, unknown>).companion).toBe(expected);
});

it("동행: 처음엔 아무 버튼도 안 눌리고 요약에 없으며, 고르면 요약 끝에 붙고 다시 누르면 풀린다", async () => {
  const w = await ready();
  expect(row(w, "더 보기").text()).not.toMatch(/혼자|친구|연인|가족/);
  await row(w, "더 보기").trigger("click");
  const pressed = () => ["solo", "friends", "couple", "family"]
    .filter((v) => w.get(`[data-testid="companion-${v}"]`).attributes("aria-pressed") === "true");
  expect(pressed()).toEqual([]);
  await w.get('[data-testid="companion-friends"]').trigger("click");
  expect(pressed()).toEqual(["friends"]);
  expect(row(w, "더 보기").get(".v").text()).toBe("예산 보통 · 친구");
  await w.get('[data-testid="companion-friends"]').trigger("click"); // 다시 누르면 풀림
  expect(pressed()).toEqual([]);
  expect(row(w, "더 보기").get(".v").text()).toBe("예산 보통 · 기본");
  await submitAndWait(w);
  expect((routeBodies[0] as Record<string, unknown>).companion).toBeNull();
});

/** 오늘(일본 시간) + n일의 YYYY-MM-DD. */
function jstPlus(n: number) {
  return new Date(Date.now() + 9 * 3600e3 + n * 86400e3).toISOString().slice(0, 10);
}

it("다른 날짜 세 칸: 빠르게 친 숫자가 한 번에 들어와도 버리지 않고 앞 칸부터 채운다", async () => {
  const w = await ready();
  await rows(w)[1].trigger("click"); // 여행 날짜
  const [y, m, d] = w.findAll('[data-testid="date-seg"] input');
  const target = jstPlus(20); // 범위 안(오늘~90일 뒤)
  const digits = target.replace(/-/g, "");
  await y.setValue(digits.slice(0, 7)); // 연도 칸에 7자리가 한 번에 들어옴(빠른 입력·자동 채움)
  expect([y, m, d].map((x) => (x.element as HTMLInputElement).value))
    .toEqual([digits.slice(0, 4), digits.slice(4, 6), digits.slice(6, 7)]);
  expect(document.activeElement).toBe(d.element);
  await d.setValue(digits.slice(6, 8)); // 이어서 마지막 숫자
  const dateRow = rows(w).find((x) => x.get(".k").text() === "여행 날짜")!;
  expect(dateRow.text()).not.toContain("· 기본");
  await submitAndWait(w);
  expect((routeBodies[0] as { trip_date: string }).trip_date).toBe(target);
});

it("다른 날짜: 없는 날짜·범위 밖이면 안내하고 고르지 않는다", async () => {
  const w = await ready();
  await rows(w)[1].trigger("click");
  const [y, m, d] = w.findAll('[data-testid="date-seg"] input');
  await y.setValue("2026");
  await m.setValue("02");
  await d.setValue("30");
  expect(w.get('[data-testid="date-error"]').text()).toBe("없는 날짜예요. 월과 일을 확인해 주세요.");
  await y.setValue("2000");
  await m.setValue("01");
  await d.setValue("05");
  expect(w.get('[data-testid="date-error"]').text()).toContain("까지 고를 수 있어요.");
  expect(w.find('[data-testid="question"]').exists()).toBe(true); // 질문이 그대로 열려 있다
});

it("조건 화면에 출발 시각 입력이 없다(D-071 ⑩)", async () => {
  const w = await ready();
  await row(w, "더 보기").trigger("click");
  expect(w.find('input[type="time"]').exists()).toBe(false);
  expect(w.text()).not.toContain("출발 시각");
});

it("예시 루트 창의 [이 조건으로 채우기]는 반나절·관광지+맛집으로 채우고 출발은 채우지 않는다", async () => {
  const w = await ready();
  await w.get('[data-testid="example-link"]').trigger("click");
  await w.get('[data-testid="example-fill"]').trigger("click");
  const dur = rows(w).find((x) => x.get(".k").text() === "기간")!;
  expect(dur.text()).toContain("반나절");
  await submitAndWait(w);
  expect(routeBodies[0]).toMatchObject({ duration: "half", themes: ["sight", "food"] });
  expect(routeBodies[0]).not.toHaveProperty("start_point");
});

// ── 출시 첫 화면 정리(D-066) ─────────────────────────────

it("첫 화면: 입력칸 아래 설명 줄이 없고 입력칸은 글자 수만 가리킨다(D-066 ①)", async () => {
  const w = await ready();
  expect(w.find("#ask-hint").exists()).toBe(false);
  expect(w.get('[data-testid="note"]').attributes("aria-describedby")).toBe("note-count");
  expect(w.get('[data-testid="condition-form"]').text()).not.toContain("골라 주세요");
});

it("화면 문구·검색 설명·공유 문구에 특정 도시 표현이 없다(고른 도시 값만, D-066 ②)", async () => {
  const w = await ready();
  const form = w.get('[data-testid="condition-form"]');
  const cityRow = row(w, "도시").text();
  expect(cityRow).toContain("오사카"); // 고른 도시 값은 조건 줄에 보인다
  expect(form.text().replace(cityRow, "")).not.toContain("오사카");
  const html = readFileSync(resolve(process.cwd(), "index.html"), "utf8") // npm test는 web-vue에서 돈다;
  expect(html).not.toMatch(/오사카|도쿄|Osaka|Tokyo/);
});

it("[예시 루트 보기]는 입력칸 아래·조건 줄 위의 상자 한 줄이고 주 버튼 아래 링크는 없다(D-066 ④)", async () => {
  const w = await ready();
  const links = w.findAll('[data-testid="example-link"]');
  expect(links).toHaveLength(1);
  const link = links[0].element, conds = w.get(".conds").element, ask = w.get(".ask").element;
  expect(ask.compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(link.compareDocumentPosition(conds) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(links[0].text()).toContain("예시 루트 보기");
});

it("예시 창: 조건 요약 한 줄 + 동선 그림 + 장소마다 한 줄 소개(D-066 ④)", async () => {
  const w = await ready();
  await w.get('[data-testid="example-link"]').trigger("click");
  const dlg = w.get('[data-testid="example"]');
  expect(dlg.get(".sub").text()).toBe("반나절 · 관광지, 맛집");
  const map = dlg.get('[data-testid="example-map"]');
  expect(map.element.tagName.toLowerCase()).toBe("svg");
  expect(map.findAll("circle")).toHaveLength(4); // 방문 순서 핀 4개(구글 이미지 아님)
  const intros = dlg.findAll(".intro");
  expect(intros).toHaveLength(4);
  expect(intros.every((i) => i.text().length > 0)).toBe(true);
});

/** 숨은 위젯 가짜: 그릴 때마다 마지막 위젯 설정을 잡아 두고, execute는 그 위젯의 결과를 낸다. */
function stubHiddenTurnstile(result: () => "pass" | "error") {
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", "1x00000000000000000000AA");
  const s = { renders: [] as Record<string, unknown>[], executes: 0 };
  let n = 0;
  vi.stubGlobal("turnstile", {
    render: (_el: unknown, o: Record<string, unknown>) => { s.renders.push(o); return `w${++n}`; },
    remove: () => {}, reset: () => {},
    execute: () => {
      const o = s.renders.at(-1) as Record<string, (t?: string) => void>;
      const k = ++s.executes;
      setTimeout(() => (result() === "pass" ? o.callback(`tok-${k}`) : o["error-callback"]()), 0);
    },
  });
  return s;
}

it.each([["통과하면 새 토큰으로 다시 추천한다", "pass"], ["실패하면 결과에 남아 버튼 띠 위에 안내한다", "error"]] as const)(
  "결과 화면 [다시 추천]도 숨은 사람 확인(D-066 ⑤): %s", async (_n, mode) => {
    let second = false;
    const s = stubHiddenTurnstile(() => (second ? mode : "pass"));
    const w = await ready();
    await submitAndWait(w);
    second = true;
    await vi.waitFor(() => expect(s.renders.length).toBe(2)); // 결과 화면 위젯도 숨김으로 그림
    expect(s.renders.every((o) => o.execution === "execute" && o.appearance === "interaction-only")).toBe(true);
    const again = w.get('[data-testid="again"]');
    expect(again.attributes("disabled")).toBeUndefined(); // 토큰 없이도 켜져 있다(누를 때 검사)
    await again.trigger("click");
    if (mode === "pass") {
      await vi.waitFor(() => expect(routeBodies).toHaveLength(2));
      expect(routeBodies[1]).toMatchObject({ turnstile_token: "tok-2" });
    } else {
      const fail = await vi.waitFor(() => w.get('[data-testid="actbar"] [data-testid="bot-fail"]'));
      expect(fail.text()).toContain("[다시 추천]");
      expect(routeBodies).toHaveLength(1);
      expect(w.find('[data-testid="result"]').exists()).toBe(true);
      expect(w.get('[data-testid="again"]').attributes("disabled")).toBeUndefined();
    }
  });

it("[다시 추천] 확인 중에 [조건 바꾸기]로 나가면 메인에 확인 실패 안내를 띄우지 않는다(D-066 ⑤)", async () => {
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", "1x00000000000000000000AA");
  let opts: Record<string, (t?: string) => void> = {};
  let n = 0;
  vi.stubGlobal("turnstile", {
    render: (_el: unknown, o: typeof opts) => { opts = o; return `w${++n}`; }, remove: () => {}, reset: () => {},
    execute: () => { if (n === 1) setTimeout(() => opts.callback("tok-1"), 0); }, // 결과 화면 위젯(2번째)은 답하지 않음 = 대화형 확인 대기
  });
  const w = await ready();
  await submitAndWait(w);
  await vi.waitFor(() => expect(n).toBe(2));
  await w.get('[data-testid="again"]').trigger("click");
  await w.get('[data-testid="back"]').trigger("click");
  await flushPromises();
  expect(w.find('[data-testid="cond-row"]').exists()).toBe(true);
  expect(w.find('[data-testid="bot-fail"]').exists()).toBe(false);
  expect(routeBodies).toHaveLength(1);
});

it("대기 화면에서 멈춘 뒤 [다시 시도]도 숨은 사람 확인을 지나 보낸다(D-066 ⑤)", async () => {
  const s = stubHiddenTurnstile(() => "pass");
  const real = globalThis.fetch as unknown as (u: string, i?: RequestInit) => Promise<Response>;
  let failed = false;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === `${API}/api/routes` && !failed) { failed = true; routeBodies.push(JSON.parse(init!.body as string)); throw new TypeError("network"); }
    return real(url, init);
  }));
  const err = vi.spyOn(console, "error").mockImplementation(() => {});
  const w = await ready();
  await w.get('[data-testid="submit"]').trigger("click");
  const retry = await vi.waitFor(() => w.get('[data-testid="retry"]'));
  expect(retry.attributes("disabled")).toBeUndefined();
  expect(s.renders.at(-1)).toMatchObject({ execution: "execute", appearance: "interaction-only" }); // 대기 화면 위젯도 숨김
  await retry.trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="result"]').exists()).toBe(true));
  expect(routeBodies[1]).toMatchObject({ turnstile_token: `tok-${s.executes}` });
  err.mockRestore();
});

it("결과 화면: 머리 아래 조건 요약 한 줄, [다시 추천]·[조건 바꾸기]는 아래 고정 띠에(D-059 ③④)", async () => {
  const w = await ready();
  await submitAndWait(w);
  expect(w.get('[data-testid="status"]').text()).toMatch(/^루트 · 2곳/);
  expect(w.get('[data-testid="route-cond"]').text()).toMatch(/^오사카 · \d+월 \d+일 \(.\) · 하루 · 난바 출발 · 관광지, 맛집 · 시내 곳곳$/);
  const bar = w.get('[data-testid="actbar"]');
  expect(bar.find('[data-testid="again"]').exists()).toBe(true);
  expect(bar.find('[data-testid="back"]').exists()).toBe(true);
  await bar.get('[data-testid="back"]').trigger("click");
  expect(w.find('[data-testid="cond-row"]').exists()).toBe(true); // 조건 화면으로 돌아옴
});

it.each([
  ["통과하면 토큰을 실어 보낸다", "pass"],
  ["실패하면 메인에 남아 주 버튼 위에 안내한다", "error"],
  ["확인 상자를 풀지 않아 시간이 지나도 버튼이 멈추지 않고 안내한다", "timeout"],
  ["검사 실행이 예외를 던져도 버튼이 멈추지 않고 안내한다", "throw"],
  ["처음 그리기가 실패했으면 누를 때 다시 그려 검사한다", "rerender"],
] as const)("숨은 사람 확인(D-054 ⑯): %s", async (_name, mode) => {
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", "1x00000000000000000000AA");
  let opts: Record<string, (t?: string) => void> & { execution?: string; appearance?: string } = {};
  let renders = 0;
  vi.stubGlobal("turnstile", {
    render: (_el: unknown, o: typeof opts) => {
      if (mode === "rerender" && renders++ === 0) throw new Error("render failed");
      opts = o; return "w1";
    },
    remove: () => {},
    reset: () => {},
    execute: () => {
      if (mode === "throw") throw new Error("execute failed");
      setTimeout(() => (mode === "pass" || mode === "rerender" ? opts.callback("tok-1")
        : opts[mode === "timeout" ? "timeout-callback" : "error-callback"]()), 0);
    },
  });
  const err = vi.spyOn(console, "error").mockImplementation(() => {});
  const w = await ready(); // 토큰 없이도 [루트 만들기]가 켜진다(누를 때 검사)
  if (mode !== "rerender") {
    await vi.waitFor(() => expect(opts.execution).toBe("execute"));
    expect(opts.appearance).toBe("interaction-only");
  }
  await w.get('[data-testid="submit"]').trigger("click");
  if (mode === "pass" || mode === "rerender") {
    await vi.waitFor(() => expect(w.find('[data-testid="result"]').exists()).toBe(true));
    expect(routeBodies[0]).toMatchObject({ turnstile_token: "tok-1" });
  } else {
    await vi.waitFor(() => expect(w.find('[data-testid="bot-fail"]').exists()).toBe(true));
    expect(routeBodies).toHaveLength(0);
    expect(w.find('[data-testid="cond-row"]').exists()).toBe(true);
    expect(w.get('[data-testid="submit"]').attributes("disabled")).toBeUndefined(); // '만드는 중'에 멈추지 않음
    if (mode === "throw") expect(err).toHaveBeenCalled(); // 원 오류는 콘솔에
  }
  err.mockRestore();
});

// 지도 칸 전환 버튼 하나가 글만 바꾼다: 기본 지도(정적 이미지)일 때 [상세 지도 보기], 상세 지도일 때 [기본 지도 보기]
const toggle = (w: VueWrapper) => w.get('[data-testid="map-toggle"]');
const staticShown = (w: VueWrapper) => w.get('[data-testid="static-wrap"]').isVisible();

it("상세 지도를 연 뒤 구글 인증 실패가 오면 정적 지도와 [상세 지도 보기]로 돌아가고 안내가 보인다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "test-map-id");
  await submitAndWait(await ready());

  await toggle(wrapper!).trigger("click");
  await vi.waitFor(() => expect(maps.onAuthFailure).toBeDefined());
  await vi.waitFor(() => expect(toggle(wrapper!).text()).toBe("기본 지도 보기")); // 상세 지도가 열림
  expect(staticShown(wrapper!)).toBe(false);

  maps.onAuthFailure!(); // 구글이 로드가 끝난 뒤 gm_authFailure를 알리는 경우
  await vi.waitFor(() => expect(toggle(wrapper!).text()).toBe("상세 지도 보기"));
  expect(staticShown(wrapper!)).toBe(true);
  expect(wrapper!.get('[data-testid="map-note"]').text()).toBe("구글 지도 인증 실패(키·허용 주소 확인)");
});

it("항목1: 상세↔기본 지도를 3번 오가도 Maps JS는 한 번만 만들고, 결과를 다시 그리지 않으며, 기본 지도 이미지는 같은 요소·주소로 남는다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "test-map-id");
  vi.mocked(createMapRenderer).mockClear();
  maps.draws = 0;
  const w = await ready();
  await submitAndWait(w);
  const img = w.get('[data-testid="static-map"]').element;
  const src = img.getAttribute("src");
  const btn = toggle(w).element;
  expect(toggle(w).text()).toBe("상세 지도 보기");

  for (let i = 0; i < 3; i++) {
    await toggle(w).trigger("click");
    await vi.waitFor(() => expect(toggle(w).text()).toBe("기본 지도 보기"));
    expect(staticShown(w)).toBe(false);
    await toggle(w).trigger("click");
    await vi.waitFor(() => expect(toggle(w).text()).toBe("상세 지도 보기"));
    expect(staticShown(w)).toBe(true);
  }
  expect(createMapRenderer).toHaveBeenCalledTimes(1);
  expect(maps.draws).toBe(1); // 같은 결과는 처음 열 때 한 번만 그림
  expect(w.get('[data-testid="static-map"]').element).toBe(img); // 이미지 요소를 버리지 않아 다시 받지 않음
  expect(img.getAttribute("src")).toBe(src);
  expect(toggle(w).element).toBe(btn); // 같은 버튼이라 전환할 때 파동이 다시 돌지 않음
});

it("map-fill: 정적 지도 이미지는 지도 칸 비율로 받고, 칸 크기가 바뀌어도 다시 받지 않는다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  let box = { w: 1100, h: 700 };
  const dims = (name: "clientWidth" | "clientHeight") => ({
    configurable: true,
    get(this: HTMLElement) { return this.classList.contains("map-wrap") ? box[name === "clientWidth" ? "w" : "h"] : 0; },
  });
  Object.defineProperty(HTMLElement.prototype, "clientWidth", dims("clientWidth"));
  Object.defineProperty(HTMLElement.prototype, "clientHeight", dims("clientHeight"));
  try {
    const w = await ready();
    await submitAndWait(w);
    const src = () => w.get('[data-testid="static-map"]').attributes("src")!;
    const first = src();
    expect(new URL(first).searchParams.get("size")).toBe("640x407");
    expect(new URL(first).searchParams.get("scale")).toBe("2");
    box = { w: 800, h: 700 }; // 창·칸 크기가 바뀜
    window.dispatchEvent(new Event("resize"));
    await toggle(w).trigger("click"); // 상세 지도 ↔ 기본 지도를 오가도
    await vi.waitFor(() => expect(toggle(w).text()).toBe("기본 지도 보기"));
    await toggle(w).trigger("click");
    await vi.waitFor(() => expect(toggle(w).text()).toBe("상세 지도 보기"));
    await nextTick();
    expect(src()).toBe(first); // 같은 결과 = 같은 주소(다시 받지 않음)
  } finally {
    delete (HTMLElement.prototype as unknown as Record<string, unknown>).clientWidth;
    delete (HTMLElement.prototype as unknown as Record<string, unknown>).clientHeight;
  }
});

const pickOf = (w: VueWrapper, id: string) => w.get(`[data-place="${id}"]`).get('[data-testid="pick"]');

it("항목2: 기본 지도의 번호를 누르거나 Enter·Space로 고르면 카드를 누른 것과 같고(다시 누르면 해제), 출발은 누를 수 없다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  const w = await ready();
  await submitAndWait(w);
  const pins = w.findAll('[data-testid="static-pin"][role="button"]');
  expect(pins).toHaveLength(2); // 출발 제외
  expect(pins.map((p) => p.attributes("aria-label"))).toEqual(["1번 도톤보리", "2번 구로몬 시장"]);
  expect(pins[0].attributes("tabindex")).toBe("0");

  await pins[1].trigger("click");
  expect(pickOf(w, "pl_b").attributes("aria-pressed")).toBe("true");
  expect(pins[1].attributes("aria-pressed")).toBe("true");
  await pins[1].trigger("click");
  expect(pickOf(w, "pl_b").attributes("aria-pressed")).toBe("false");

  await pins[0].trigger("keydown", { key: "Enter" });
  expect(pickOf(w, "pl_a").attributes("aria-pressed")).toBe("true");
  await pins[1].trigger("keydown", { key: " " });
  expect(pickOf(w, "pl_a").attributes("aria-pressed")).toBe("false");
  expect(pickOf(w, "pl_b").attributes("aria-pressed")).toBe("true");
});

it("항목2: 상세 지도의 번호 핀을 누르면 그 카드가 골라진다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "test-map-id");
  const w = await ready();
  await submitAndWait(w);
  await toggle(w).trigger("click");
  await vi.waitFor(() => expect(toggle(w).text()).toBe("기본 지도 보기"));
  maps.onPick!("pl_b");
  await nextTick();
  expect(pickOf(w, "pl_b").attributes("aria-pressed")).toBe("true");
});

it("항목3: 지도에서 고른 카드가 시간표 칸에 다 보이면 스크롤하지 않고, 잘려 있으면 잘린 만큼만 움직인다(카드를 눌렀을 땐 스크롤 없음)", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  const w = await ready();
  await submitAndWait(w);
  const box = w.get(".panel-scroll").element as HTMLElement;
  const scrollBy = vi.fn();
  box.scrollBy = scrollBy as typeof box.scrollBy;
  const rect = (el: Element, top: number, bottom: number) =>
    vi.spyOn(el, "getBoundingClientRect").mockReturnValue({ top, bottom } as DOMRect);
  rect(box, 0, 400);
  rect(w.get('[data-place="pl_a"]').element, 10, 100); // 다 보임
  rect(w.get('[data-place="pl_b"]').element, 380, 500); // 아래로 잘림
  const pins = w.findAll('[data-testid="static-pin"][role="button"]');

  await pins[0].trigger("click");
  await flushPromises();
  expect(scrollBy).not.toHaveBeenCalled();

  await pins[1].trigger("click");
  await flushPromises();
  expect(scrollBy).toHaveBeenCalledTimes(1);
  expect(scrollBy.mock.calls[0][0]).toMatchObject({ top: 500 - (400 - 8) });

  scrollBy.mockClear();
  await pins[1].trigger("click"); // 고르기 해제는 스크롤 안 함
  await pickOf(w, "pl_b").trigger("click"); // 카드에서 고르기도 스크롤 안 함
  await flushPromises();
  expect(scrollBy).not.toHaveBeenCalled();
});

// ── L7 의견(D-061): 별점(반 개 단위), 장소 신고, 첫 결과 뒤 묻기 창 ─────────────────

it("별점 묻기 창: 반 개로 고르고 [제출하기] → rec_id·별점만 보내고, 감사 문구가 2초 뒤 내려가며 창이 사라진다", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const w = await ready();
  await submitAndWait(w);
  await vi.advanceTimersByTimeAsync(4000);
  const vote = w.get('[data-testid="fb-prompt"]');
  expect(vote.get('[data-testid="fb-submit"]').attributes("disabled")).toBeDefined(); // 별을 고르기 전
  await vote.get('[data-testid="star-3-l"]').trigger("click"); // 넷째 별 왼쪽 반 = 3.5
  const slider = vote.get('[data-testid="stars"]');
  expect(slider.attributes("aria-valuenow")).toBe("3.5");
  expect(slider.attributes("aria-valuetext")).toBe("5점 중 3.5점");
  await vote.get('[data-testid="fb-submit"]').trigger("click");
  await flushPromises(); // waitFor는 가짜 시계를 함께 돌리므로 여기서는 쓰지 않는다(2초 재기)
  expect(feedbackBodies).toEqual([{ rec_id: "r1", kind: "rating", stars: 3.5 }]);
  expect(w.get('[data-testid="fb-thanks"]').text()).toBe("제출해주셔서 감사합니다!");
  expect(w.find('[data-testid="fb-prompt"] [data-testid="stars"]').exists()).toBe(false); // 제출 뒤에는 바꿀 수 없다
  await vi.advanceTimersByTimeAsync(1900);
  expect(w.get('[data-testid="fb-thanks"]').classes()).not.toContain("leaving");
  await vi.advanceTimersByTimeAsync(100); // 2초 뒤 내려가기 시작
  expect(w.get('[data-testid="fb-thanks"]').classes()).toContain("leaving");
  await vi.advanceTimersByTimeAsync(400);
  expect(w.find('[data-testid="fb-prompt"]').exists()).toBe(false); // 자리를 차지하지 않는다
  expect(feedbackBodies).toHaveLength(1);
});

it("별점은 키보드로 반 개씩 움직인다(화살표·Home·End)", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const w = await ready();
  await submitAndWait(w);
  await vi.advanceTimersByTimeAsync(4000);
  const slider = w.get('[data-testid="fb-prompt"] [data-testid="stars"]');
  expect(slider.attributes("role")).toBe("slider");
  expect(slider.attributes("aria-valuetext")).toBe("아직 고르지 않음");
  for (const key of ["ArrowRight", "ArrowRight", "ArrowUp"]) await slider.trigger("keydown", { key });
  expect(slider.attributes("aria-valuenow")).toBe("1.5");
  await slider.trigger("keydown", { key: "ArrowLeft" });
  expect(slider.attributes("aria-valuenow")).toBe("1");
  await slider.trigger("keydown", { key: "End" });
  expect(slider.attributes("aria-valuenow")).toBe("5");
  await slider.trigger("keydown", { key: "Home" });
  expect(slider.attributes("aria-valuenow")).toBe("0.5");
});

it("A7: 신고를 보내면 초점은 창의 [닫기]로 간다(보내기 버튼이 사라져도 BODY로 떨어지지 않음)", async () => {
  const w = await ready();
  await submitAndWait(w);
  await w.findAll('[data-testid="report"]')[0].trigger("click");
  const dlg = w.get('[data-testid="report-dialog"]');
  await dlg.get('input[value="closed"]').setValue(true);
  await dlg.get("form").trigger("submit");
  await vi.waitFor(() => expect(document.activeElement).toBe(w.get('[data-testid="report-done"]').element));
});

it("장소 [정보가 틀렸어요] → 사유를 골라 보내면 장소 id·사유만 보내고 '보냈어요'를 보인다", async () => {
  const w = await ready();
  await submitAndWait(w);
  await w.findAll('[data-testid="report"]')[1].trigger("click");
  const dlg = w.get('[data-testid="report-dialog"]');
  expect(dlg.text()).toContain("구로몬 시장");
  expect(dlg.get('[data-testid="report-send"]').attributes("disabled")).toBeDefined(); // 사유를 고르기 전
  await dlg.get('input[value="location"]').setValue(true);
  await dlg.get('[data-testid="report-send"]').trigger("click");
  await vi.waitFor(() => expect(dlg.text()).toContain("보냈어요"));
  expect(feedbackBodies).toEqual([{ rec_id: "r1", kind: "report", place_id: "pl_b", reason: "location" }]);
  expect(dlg.find("textarea").exists()).toBe(false); // 글 칸은 '그 밖의 문제'를 고를 때만
});

it("신고에서 '그 밖의 문제'를 고르면 글 칸이 열리고, 적은 글이 사유와 함께 간다", async () => {
  const w = await ready();
  await submitAndWait(w);
  await w.findAll('[data-testid="report"]')[1].trigger("click");
  const dlg = w.get('[data-testid="report-dialog"]');
  expect(dlg.find('[data-testid="report-note"]').exists()).toBe(false);
  await dlg.get('input[value="other"]').setValue(true);
  const note = dlg.get('[data-testid="report-note"]');
  expect(note.attributes("maxlength")).toBe("300");
  expect(dlg.text()).toContain("개인정보"); // 이름·연락처를 적지 말라는 안내
  await note.setValue("  주말에는 문을 일찍 닫아요 ");
  expect(dlg.text()).toContain("17/300");
  await dlg.get('[data-testid="report-send"]').trigger("click");
  await vi.waitFor(() => expect(dlg.text()).toContain("보냈어요"));
  expect(feedbackBodies).toEqual([{ rec_id: "r1", kind: "report", place_id: "pl_b", reason: "other", note: "주말에는 문을 일찍 닫아요" }]);
});

it("의견을 너무 자주 보내면(429) 무엇을 하면 되는지 안내한다", async () => {
  feedbackStatus = 429;
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const w = await ready();
  await submitAndWait(w);
  await vi.advanceTimersByTimeAsync(5000);
  await w.get('[data-testid="fb-prompt"] [data-testid="star-4-r"]').trigger("click");
  await w.get('[data-testid="fb-submit"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="fb-prompt"]').text()).toContain("한 시간쯤 뒤에"));
  expect(w.find('[data-testid="fb-thanks"]').exists()).toBe(false); // 저장 안 됐으면 감사 문구 없이
  expect(w.get('[data-testid="fb-prompt"] [data-testid="stars"]').attributes("aria-valuenow")).toBe("5"); // 고른 별은 그대로, 다시 보낼 수 있음
});

it("첫 결과가 나오고 몇 초 뒤 의견 묻기 창이 한 번 뜨고, 답하면 이 탭에서는 다시 뜨지 않는다", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const w = await ready();
  await submitAndWait(w);
  expect(w.find('[data-testid="fb-prompt"]').exists()).toBe(false); // 결과가 나오자마자는 아님
  await vi.advanceTimersByTimeAsync(4000);
  const prompt = w.get('[data-testid="fb-prompt"]');
  expect(w.get('[data-testid="actbar"]').find('[data-testid="fb-prompt"]').exists()).toBe(true); // 아래 띠 안: 결과를 가리지 않음
  expect(prompt.get('[data-testid="fb-submit"]').attributes("disabled")).toBeDefined();
  await prompt.get('[data-testid="star-3-r"]').trigger("click");
  await prompt.get('[data-testid="fb-submit"]').trigger("click");
  await vi.waitFor(() => expect(feedbackBodies).toEqual([{ rec_id: "r1", kind: "rating", stars: 4 }]));
  expect(sessionStorage.getItem("ai-travel:feedback-asked")).toBe("1");
  await vi.waitFor(() => expect(w.get('[data-testid="fb-thanks"]').text()).toBe("제출해주셔서 감사합니다!"));
  expect(w.find('[data-testid="fb-prompt"] [data-testid="stars"]').exists()).toBe(false);
  await vi.advanceTimersByTimeAsync(2500);
  expect(w.find('[data-testid="fb-prompt"]').exists()).toBe(false); // 감사 문구가 내려간 뒤 창이 사라짐

  await w.get('[data-testid="again"]').trigger("click"); // 다시 추천 → 새 결과
  await vi.waitFor(() => expect(routeBodies).toHaveLength(2));
  await vi.waitFor(() => expect(w.find('[data-testid="result"]').exists()).toBe(true));
  await vi.advanceTimersByTimeAsync(5000);
  expect(w.find('[data-testid="fb-prompt"]').exists()).toBe(false);
});

async function lowRating(w: Awaited<ReturnType<typeof ready>>, star = "star-1-r") { // 별 2개
  await vi.advanceTimersByTimeAsync(4000);
  await w.get(`[data-testid="fb-prompt"] [data-testid="${star}"]`).trigger("click");
  await w.get('[data-testid="fb-submit"]').trigger("click");
  await vi.waitFor(() => expect(feedbackBodies).toHaveLength(1));
}

it("별점 3점 이하면 감사 문구 대신 글 의견 창이 열리고, 글은 500자까지·보내면 글 의견만 따로 간다", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const w = await ready();
  await submitAndWait(w);
  await lowRating(w);
  expect(feedbackBodies).toEqual([{ rec_id: "r1", kind: "rating", stars: 2 }]); // 별점은 글과 따로 먼저 저장
  await vi.waitFor(() => expect(w.find('[data-testid="fb-comment"]').exists()).toBe(true));
  expect(w.find('[data-testid="fb-prompt"]').exists()).toBe(false);
  expect(w.find('[data-testid="fb-thanks"]').exists()).toBe(false);
  const box = w.get('[data-testid="fb-comment-text"]');
  expect(box.attributes("maxlength")).toBe("500");
  expect(w.get('[data-testid="fb-comment-send"]').attributes("disabled")).toBeDefined(); // 글을 쓰기 전
  await box.setValue("   ");
  expect(w.get('[data-testid="fb-comment-send"]').attributes("disabled")).toBeDefined(); // 공백만
  await box.setValue("  길이 너무 멀어요 ");
  expect(w.get('[data-testid="fb-comment-count"]').text()).toBe("12/500");
  await w.get('[data-testid="fb-comment-send"]').trigger("click");
  await vi.waitFor(() => expect(feedbackBodies).toHaveLength(2));
  expect(feedbackBodies[1]).toEqual({ rec_id: "r1", kind: "comment", note: "길이 너무 멀어요" });
  await vi.waitFor(() => expect(w.get('[data-testid="fb-comment-thanks"]').text()).toBe("제출해주셔서 감사합니다!"));
  await vi.advanceTimersByTimeAsync(2500);
  expect(w.find('[data-testid="fb-comment"]').exists()).toBe(false);
});

it("글 의견 창은 [닫기]로 건너뛸 수 있고 글은 보내지 않는다(별점은 이미 저장됨)", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const w = await ready();
  await submitAndWait(w);
  await lowRating(w, "star-2-r"); // 3점
  await vi.waitFor(() => expect(w.find('[data-testid="fb-comment"]').exists()).toBe(true));
  await w.get('[data-testid="fb-comment-close"]').trigger("click");
  expect(w.find('[data-testid="fb-comment"]').exists()).toBe(false);
  expect(feedbackBodies).toHaveLength(1);
});

it("별점 3.5점 이상이면 글 의견 창 없이 감사 문구만", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const w = await ready();
  await submitAndWait(w);
  await lowRating(w, "star-3-l"); // 3.5점
  await vi.waitFor(() => expect(w.find('[data-testid="fb-thanks"]').exists()).toBe(true));
  expect(w.find('[data-testid="fb-comment"]').exists()).toBe(false);
});

it("글 의견 보내기가 실패하면(429) 안내를 보이고 쓴 글은 그대로 두어 다시 보낼 수 있다", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const w = await ready();
  await submitAndWait(w);
  await lowRating(w);
  await vi.waitFor(() => expect(w.find('[data-testid="fb-comment"]').exists()).toBe(true));
  feedbackStatus = 429;
  await w.get('[data-testid="fb-comment-text"]').setValue("아쉬워요");
  await w.get('[data-testid="fb-comment-send"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="fb-comment"]').text()).toContain("한 시간쯤 뒤에"));
  expect((w.get('[data-testid="fb-comment-text"]').element as HTMLTextAreaElement).value).toBe("아쉬워요");
  expect(w.find('[data-testid="fb-comment-thanks"]').exists()).toBe(false);
});

it("의견 묻기 창은 [닫기]로 바로 닫히고 다시 뜨지 않는다", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const w = await ready();
  await submitAndWait(w);
  await vi.advanceTimersByTimeAsync(4000);
  await w.get('[data-testid="fb-close"]').trigger("click");
  expect(w.find('[data-testid="fb-prompt"]').exists()).toBe(false);
  expect(feedbackBodies).toEqual([]);
  expect(sessionStorage.getItem("ai-travel:feedback-asked")).toBe("1");
});

it("결과가 나오고 묻기 창이 뜨기 전에 [조건 바꾸기]로 나가면 띄우지 않는다", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const w = await ready();
  await submitAndWait(w);
  await w.get('[data-testid="back"]').trigger("click");
  await vi.advanceTimersByTimeAsync(5000);
  expect(sessionStorage.getItem("ai-travel:feedback-asked")).toBeNull(); // 아직 묻지 않음 → 다음 결과에서 묻는다
});

// ── 제출 때 날짜 검사(설계/디자인/screens/메인.md 3절 "제출 때 검사" 수용 기준 ①~⑧) ──

async function openDate(w: VueWrapper) {
  await row(w, "여행 날짜").trigger("click");
  return w.findAll('[data-testid="date-seg"] input');
}
const invalid = (segs: ReturnType<VueWrapper["findAll"]>) => segs.map((x) => x.attributes("aria-invalid") === "true");
/** 오늘+n일 중 일이 1~3인 첫 날(한 자리 일 "1"을 쳐도 다음 숫자를 기다리는 날). */
function singleDigitDay() {
  for (let n = 2; n < 60; n++) { const d = jstPlus(n); if (+d.slice(8) <= 3) return d; }
  throw new Error("unreachable");
}

it("① 연도만 쓰고 [루트 만들기] → 요청·사람 확인 없음, 월·일 안내, 초점 월 칸, 월·일 aria-invalid", async () => {
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", "1x00000000000000000000AA");
  const execute = vi.fn();
  vi.stubGlobal("turnstile", { render: () => "w1", remove: () => {}, reset: () => {}, execute });
  const w = await ready();
  const segs = await openDate(w);
  await segs[0].setValue(jstPlus(20).slice(0, 4));
  await w.get('[data-testid="submit"]').trigger("click");
  await flushPromises();
  expect(routeBodies).toHaveLength(0);
  expect(execute).not.toHaveBeenCalled();
  expect(w.get('[data-testid="date-error"]').text()).toBe("월·일을 입력해 주세요.");
  expect(document.activeElement).toBe(segs[1].element);
  expect(invalid(segs)).toEqual([false, true, true]);
});

it("⑤ ①에서 월·일을 맞게 채우면 안내·aria-invalid가 사라지고 그 날짜로 골라진다", async () => {
  const w = await ready();
  const segs = await openDate(w);
  const t = jstPlus(20);
  await segs[0].setValue(t.slice(0, 4));
  await w.get('[data-testid="submit"]').trigger("click");
  await segs[1].setValue(t.slice(5, 7));
  expect(w.get('[data-testid="date-error"]').text()).toBe(""); // 아직 덜 참: 안내를 지운다
  expect(invalid(segs)).toEqual([false, false, false]);
  await segs[2].setValue(t.slice(8, 10));
  expect(w.find('[data-testid="date-seg"]').exists()).toBe(false); // 골라져 다음 질문으로
  expect(row(w, "여행 날짜").text()).not.toContain("· 기본");
  await submitAndWait(w);
  expect((routeBodies[0] as { trip_date: string }).trip_date).toBe(t);
});

it("② 없는 날짜 → 요청 없음, 안내, 초점 일 칸", async () => {
  const w = await ready();
  const segs = await openDate(w);
  await segs[0].setValue("2027");
  await segs[1].setValue("02");
  await segs[2].setValue("30");
  segs[0].element.focus();
  await w.get('[data-testid="submit"]').trigger("click");
  await flushPromises();
  expect(routeBodies).toHaveLength(0);
  expect(w.get('[data-testid="date-error"]').text()).toBe("없는 날짜예요. 월과 일을 확인해 주세요.");
  expect(document.activeElement).toBe(segs[2].element);
  expect(invalid(segs)).toEqual([false, false, true]);
});

it("③ 범위 밖 → 요청 없음, 범위 안내, 초점 연도 칸", async () => {
  const w = await ready();
  const segs = await openDate(w);
  await segs[0].setValue("2000");
  await segs[1].setValue("01");
  await segs[2].setValue("05");
  await w.get('[data-testid="submit"]').trigger("click");
  await flushPromises();
  expect(routeBodies).toHaveLength(0);
  expect(w.get('[data-testid="date-error"]').text()).toContain("까지 고를 수 있어요.");
  expect(document.activeElement).toBe(segs[0].element);
  expect(invalid(segs)).toEqual([true, false, false]);
});

it("④ 세 칸 모두 비우고 [루트 만들기] → 그 전에 고른 날짜로 요청", async () => {
  const w = await ready();
  await openDate(w);
  await w.findAll('[data-testid="question"] .opt')[1].trigger("click"); // 모레
  const dayAfter = jstPlus(2);
  await openDate(w);
  await submitAndWait(w);
  expect((routeBodies[0] as { trip_date: string }).trip_date).toBe(dayAfter);
});

it("⑦ 일 한 자리에서 [루트 만들기] → 0을 붙여 그 날짜로 요청, 다음 질문은 열지 않음", async () => {
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", "1x00000000000000000000AA");
  let opts: Record<string, () => void> = {};
  vi.stubGlobal("turnstile", { render: (_e: unknown, o: typeof opts) => { opts = o; return "w1"; },
    remove: () => {}, reset: () => {}, execute: () => setTimeout(() => opts["error-callback"](), 0) });
  const w = await ready();
  const segs = await openDate(w);
  const t = singleDigitDay();
  await segs[0].setValue(t.slice(0, 4));
  await segs[1].setValue(t.slice(5, 7));
  await segs[2].setValue(String(+t.slice(8)));
  await w.get('[data-testid="submit"]').trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="bot-fail"]').exists()).toBe(true)); // 사람 확인까지 갔다(막지 않음)
  expect((segs[2].element as HTMLInputElement).value).toBe(t.slice(8));
  expect(w.get('[data-testid="question"] h2').text()).toBe("언제 가나요?"); // 다음 질문을 열지 않음
  expect(row(w, "기간").text()).toContain("· 기본");
  expect(w.get('[data-testid="date-error"]').text()).toBe("");
});

it("⑦ 사람 확인 없이 보내면 0을 붙인 날짜가 요청에 실린다", async () => {
  const w = await ready();
  const segs = await openDate(w);
  const t = singleDigitDay();
  await segs[0].setValue(t.slice(0, 4));
  await segs[1].setValue(t.slice(5, 7));
  await segs[2].setValue(String(+t.slice(8)));
  await submitAndWait(w);
  expect((routeBodies[0] as { trip_date: string }).trip_date).toBe(t);
});

it("⑧ 연도 3자리만 → 요청 없음, 연도 4자리 안내, 초점 연도 칸, 세 칸 모두 aria-invalid", async () => {
  const w = await ready();
  const segs = await openDate(w);
  await segs[0].setValue("202");
  await w.get('[data-testid="submit"]').trigger("click");
  await flushPromises();
  expect(routeBodies).toHaveLength(0);
  expect(w.get('[data-testid="date-error"]').text()).toBe("연도는 4자리로 입력해 주세요.");
  expect(document.activeElement).toBe(segs[0].element);
  expect(invalid(segs)).toEqual([true, true, true]);
});

it("결과 카드 지도 링크: 보이는 글 '구글 지도', 읽기 이름 '구글 지도에서 열기(새 창)'", async () => {
  const w = await ready();
  await submitAndWait(w);
  const link = w.findAll('[data-testid="place-card"]')[0].get('[data-testid="place-map"]');
  expect(link.attributes("target")).toBe("_blank");
  expect(link.text()).toBe("구글 지도에서 열기(새 창)"); // textContent = 화면 읽기 이름
  expect(link.get(".sr").text()).toBe("에서 열기(새 창)");
  expect(link.text().replace(link.get(".sr").text(), "")).toBe("구글 지도");
});

it("결과 카드 링크 셋: 이름은 그대로, [정보가 틀렸어요]는 늘 둘째 줄(줄 나눔 표시 뒤), 초점 순서는 화면 순서대로", async () => {
  const w = await ready();
  await submitAndWait(w);
  for (const card of w.findAll('[data-testid="place-card"]')) {
    const kids = card.get(".acts").element.children;
    expect([...kids].map((e) => (e as HTMLElement).dataset.testid ?? e.className)).toEqual(["place-map", "replace", "acts-break", "report"]);
    expect(kids[2].getAttribute("aria-hidden")).toBe("true");
    expect(kids[2].textContent).toBe("");
    expect(card.get('[data-testid="replace"]').text()).toBe("다른 곳으로 바꾸기");
    expect(card.get('[data-testid="report"]').text()).toBe("정보가 틀렸어요");
  }
});

// ── 출시 감사 담당 D(설계/디자인/research/출시감사_2026-12-09.md): 초점·알림·이름·상태 ─────────────────

/** routes 요청은 받기만 하고 끝나지 않는 스트림(대기 화면에 머무름), replace는 주어진 응답. */
function stubFetch(opts: { hang?: boolean; routeStatus?: number; replace?: () => Response }) {
  const real = globalThis.fetch as unknown as (u: string, i?: RequestInit) => Promise<Response>;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === `${API}/api/routes` && opts.routeStatus) {
      routeBodies.push(JSON.parse(init!.body as string));
      return new Response(JSON.stringify({ type: "error", code: "INTERNAL", hint: "" }), { status: opts.routeStatus });
    }
    if (url === `${API}/api/routes` && opts.hang) {
      routeBodies.push(JSON.parse(init!.body as string));
      const body = new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode('event: accepted\ndata: {"type":"accepted","rec_id":"r1"}\n\n')); } });
      return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    if (url === `${API}/api/routes/replace` && opts.replace) return opts.replace();
    return real(url, init);
  }));
}
const REPLACED = {
  rec_id: "r1", replaced_id: "pl_b", place: place("pl_c", "신세카이", "新世界", "sight"),
  intro: { type: "intro", id: "pl_c", text: "옛 거리 분위기", basis: "template", attribution: null },
  route: { type: "route", order: ["pl_a", "pl_c"], legs: [leg("start", "pl_a"), leg("pl_a", "pl_c")] },
};

it("A7: [루트 만들기] 뒤 초점은 대기 제목으로 간다(BODY로 떨어지지 않음)", async () => {
  stubFetch({ hang: true });
  const w = await ready();
  await w.get('[data-testid="submit"]').trigger("click");
  await vi.waitFor(() => expect(document.activeElement?.textContent).toBe("루트를 만드는 중"));
  expect(document.activeElement?.tagName).toBe("H2");
});

it("A7: 결과가 오면 초점은 결과 머리로 간다", async () => {
  const w = await ready();
  await submitAndWait(w);
  await vi.waitFor(() => expect(document.activeElement).toBe(w.get('[data-testid="status"]').element));
});

it("A24: 정적 지도 [+]·[−]는 확대 끝에 닿으면 비활성", async () => {
  const m = mount(StaticMap, { attachTo: document.body, props: { src: "x.png", alt: "지도", overlay: { lines: [], pins: [] }, focus: null } });
  try {
    const zin = m.get('[data-testid="zoom-in"]');
    const zout = m.get('[data-testid="zoom-out"]');
    expect(zout.attributes("disabled")).toBeDefined(); // 처음 = 가장 작게
    expect(zin.attributes("disabled")).toBeUndefined();
    for (let i = 0; i < 9; i++) await zin.trigger("click");
    expect(zin.attributes("disabled")).toBeDefined();
    expect(zout.attributes("disabled")).toBeUndefined();
  } finally { m.unmount(); }
});

it("정적 지도가 숨어 크기가 0이 되어도 핀 크기는 마지막 정상 값을 유지하고, 다시 보이면 전과 같다", async () => {
  let report: (w: number, h: number) => void = () => {};
  vi.stubGlobal("ResizeObserver", class {
    constructor(cb: ResizeObserverCallback) {
      report = (w, h) => cb([{ contentRect: { width: w, height: h } } as ResizeObserverEntry], this as never);
    }
    observe() {} disconnect() {} unobserve() {}
  });
  const overlay = { lines: [], pins: [{ id: "p1", label: "1", x: 100, y: 100, start: false }] } as never;
  const m = mount(StaticMap, { attachTo: document.body, props: { src: "x.png", alt: "지도", overlay, focus: null } });
  try {
    const r = () => m.get('[data-testid="static-pin"] circle:not(.pin-hit):not(.pin-ring)').attributes("r");
    report(320, 320);
    await nextTick();
    const before = r();
    expect(Number.isFinite(Number(before))).toBe(true);
    report(0, 0); // v-show로 숨김(display:none)
    await nextTick();
    expect(r()).toBe(before);
    report(320, 320); // 다시 보임
    await nextTick();
    expect(r()).toBe(before);
  } finally { m.unmount(); }
});

it("A7·A22: 바꾸기가 끝나면 초점은 바뀐 카드로, 바뀐 내용은 상태 알림으로", async () => {
  stubFetch({ replace: () => new Response(JSON.stringify(REPLACED), { status: 200 }) });
  const w = await ready();
  await submitAndWait(w);
  const btn = w.findAll('[data-testid="replace"]')[1];
  (btn.element as HTMLElement).focus();
  await btn.trigger("click");
  await w.get('[data-testid="replace-dislike"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="replace-status"]').text()).toBe("2번 장소가 신세카이로 바뀌었어요."));
  expect(w.get('[data-testid="replace-status"]').attributes("role")).toBe("status");
  expect(w.get('[data-testid="result"]').text()).not.toMatch(/\d{1,2}:\d{2}/); // 바꾼 뒤에도 시각 없음(D-071 ⑩)
  const card = w.findAll('[data-testid="place-card"]')[1];
  await vi.waitFor(() => expect(document.activeElement).toBe(card.get('[data-testid="pick"]').element));
});

it("D-068: [다른 곳으로 바꾸기]는 먼저 이유를 묻고, '마음에 안 들어요'는 신고 없이 바꾼다", async () => {
  stubFetch({ replace: () => new Response(JSON.stringify(REPLACED), { status: 200 }) });
  const w = await ready();
  await submitAndWait(w);
  await w.findAll('[data-testid="replace"]')[1].trigger("click");
  const dlg = w.get('[data-testid="replace-dialog"]');
  expect(dlg.text()).toContain("구로몬 시장");
  expect(dlg.get('[data-testid="replace-dislike"]').text()).toBe("마음에 안 들어요");
  expect(dlg.get('[data-testid="replace-closed"]').text()).toBe("폐업했어요");
  expect(w.get('[data-testid="replace-status"]').text()).toBe(""); // 고르기 전에는 바꾸지 않는다
  await dlg.get('[data-testid="replace-dislike"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="replace-status"]').text()).toBe("2번 장소가 신세카이로 바뀌었어요."));
  expect(feedbackBodies).toEqual([]);
});

it("D-068: 바꾸기에서 '폐업했어요'는 폐업 신고(closed)를 보내고 바꾼다", async () => {
  stubFetch({ replace: () => new Response(JSON.stringify(REPLACED), { status: 200 }) });
  const w = await ready();
  await submitAndWait(w);
  await w.findAll('[data-testid="replace"]')[1].trigger("click");
  await w.get('[data-testid="replace-closed"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="replace-status"]').text()).toBe("2번 장소가 신세카이로 바뀌었어요."));
  await vi.waitFor(() => expect(feedbackBodies).toEqual([{ rec_id: "r1", kind: "report", place_id: "pl_b", reason: "closed" }]));
});

it("D-068: 바꾸기 이유 창을 닫으면 바꾸지 않는다", async () => {
  stubFetch({ replace: () => new Response(JSON.stringify(REPLACED), { status: 200 }) });
  const w = await ready();
  await submitAndWait(w);
  await w.findAll('[data-testid="replace"]')[1].trigger("click");
  await w.get('[data-testid="replace-cancel"]').trigger("click");
  await new Promise((r) => setTimeout(r, 20));
  expect(w.get('[data-testid="replace-status"]').text()).toBe("");
  expect(feedbackBodies).toEqual([]);
});

it("D-068: '폐업했어요'는 신고를 바꾸기보다 먼저 보내고, 신고가 실패해도 바꾼다", async () => {
  feedbackStatus = 500;
  let feedbackBeforeReplace = -1;
  stubFetch({ replace: () => { feedbackBeforeReplace = feedbackBodies.length; return new Response(JSON.stringify(REPLACED), { status: 200 }); } });
  const w = await ready();
  await submitAndWait(w);
  vi.spyOn(console, "error").mockImplementation(() => {});
  await w.findAll('[data-testid="replace"]')[1].trigger("click");
  await w.get('[data-testid="replace-closed"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="replace-status"]').text()).toBe("2번 장소가 신세카이로 바뀌었어요."));
  expect(feedbackBeforeReplace).toBe(1);
  expect(feedbackBodies).toEqual([{ rec_id: "r1", kind: "report", place_id: "pl_b", reason: "closed" }]);
});

it("D-068: 바꾸기 이유 창은 Esc나 바깥 클릭으로 닫히고 아무 요청도 보내지 않는다", async () => {
  let replaces = 0;
  stubFetch({ replace: () => { replaces++; return new Response(JSON.stringify(REPLACED), { status: 200 }); } });
  const w = await ready();
  await submitAndWait(w);
  const btn = w.findAll('[data-testid="replace"]')[1];
  const dlg = w.get('[data-testid="replace-dialog"]');
  const out = { clientX: -1, clientY: -1 }; // 창 사각형 밖 = 바깥 어두운 영역
  await btn.trigger("click");
  (dlg.element as HTMLDialogElement).close(); // 브라우저의 Esc는 창을 닫기만 한다(실제 Esc는 목업 375 실측으로 확인)
  expect((dlg.element as HTMLDialogElement).open).toBe(false);
  await btn.trigger("click");
  await dlg.get("h2").trigger("pointerdown"); // 창 안에서 누르고 바깥에서 떼면 닫지 않음
  await dlg.trigger("click", out);
  await dlg.trigger("pointerdown"); // 창 안쪽 여백(대상은 dialog, 점은 창 안)은 닫지 않음
  await dlg.trigger("click");
  expect((dlg.element as HTMLDialogElement).open).toBe(true);
  await dlg.trigger("pointerdown", out);
  await dlg.trigger("click", out);
  expect((dlg.element as HTMLDialogElement).open).toBe(false);
  await new Promise((r) => setTimeout(r, 20));
  expect(replaces).toBe(0);
  expect(feedbackBodies).toEqual([]);
  expect(w.get('[data-testid="replace-status"]').text()).toBe("");
});

it("D-068: 신고 사유 '문을 닫았거나 없어졌어요'는 진한 글씨로 강조한다", async () => {
  const w = await ready();
  await submitAndWait(w);
  await w.findAll('[data-testid="report"]')[0].trigger("click");
  const strong = w.get('[data-testid="report-dialog"] strong');
  expect(strong.text()).toBe("문을 닫았거나 없어졌어요");
});

it("A8: 바꾸기 실패 문구는 그 카드 안 버튼 줄 아래에 뜬다", async () => {
  stubFetch({ replace: () => new Response(JSON.stringify({ type: "error", code: "NOT_ENOUGH_CANDIDATES", hint: "x" }), { status: 409 }) });
  const w = await ready();
  await submitAndWait(w);
  await w.findAll('[data-testid="replace"]')[1].trigger("click");
  await w.get('[data-testid="replace-dislike"]').trigger("click");
  const card = w.findAll('[data-testid="place-card"]')[1];
  const err = await vi.waitFor(() => card.get('[data-testid="replace-error"]'));
  expect(err.attributes("role")).toBe("alert");
  expect(w.findAll('[data-testid="replace-error"]')).toHaveLength(1);
  expect(w.findAll('[data-testid="place-card"]')[0].find('[data-testid="replace-error"]').exists()).toBe(false);
});

it("A9: 카드 선택은 카드 안 진짜 버튼(이름·aria-pressed)으로, 목록 구조는 그대로", async () => {
  const w = await ready();
  await submitAndWait(w);
  const card = w.findAll('[data-testid="place-card"]')[0];
  expect(card.element.tagName).toBe("LI");
  expect(card.attributes("tabindex")).toBeUndefined();
  const pick = card.get('[data-testid="pick"]');
  expect(pick.element.tagName).toBe("BUTTON");
  expect(pick.text()).toBe("도톤보리道頓堀 지도에서 보기");
  expect(pick.attributes("aria-pressed")).toBe("false");
  await pick.trigger("click");
  expect(pick.attributes("aria-pressed")).toBe("true");
  expect(card.classes()).toContain("selected");
  const legPick = w.findAll('[data-testid="leg"]')[0].get('[data-testid="pick"]');
  expect(legPick.text()).toBe("도보 10분 · 800m 구간 지도에서 보기");
  await legPick.trigger("click");
  expect(legPick.attributes("aria-pressed")).toBe("true");
  expect(pick.attributes("aria-pressed")).toBe("false");
});

it("A7: 의견 묻기 창에서 제출하면 제출 버튼이 사라지므로 초점은 [다시 추천]으로", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const w = await ready();
  await submitAndWait(w);
  await vi.advanceTimersByTimeAsync(5000);
  const send = await vi.waitFor(() => w.get('[data-testid="fb-submit"]'));
  await w.get('[data-testid="fb-prompt"] [data-testid="star-4-r"]').trigger("click");
  (send.element as HTMLElement).focus();
  await send.trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="fb-thanks"]').exists()).toBe(true));
  await vi.waitFor(() => expect(document.activeElement).toBe(w.get('[data-testid="again"]').element));
});

it("A19: 스트림 시작 전 서버 오류면 제목 '루트를 만들지 못했어요', 단계 줄·자리 표시 없이 오류 상자만", async () => {
  stubFetch({ routeStatus: 500 });
  const w = await ready();
  await w.get('[data-testid="submit"]').trigger("click");
  await vi.waitFor(() => w.get('[data-testid="retry"]'));
  expect(w.get(".waiting .route-head").text()).toBe("루트를 만들지 못했어요");
  expect(w.find('[data-testid="stages"]').exists()).toBe(false);
  expect(w.find(".arr li.wait").exists()).toBe(false);
});

it("A20: 도시 목록을 못 받으면 해요체 안내만 보이고 원문 오류는 콘솔로", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
  const err = vi.spyOn(console, "error").mockImplementation(() => {});
  wrapper = mount(App, { attachTo: document.body });
  const band = await vi.waitFor(() => wrapper!.get(".band"));
  expect(band.text()).toBe("도시 목록을 불러오지 못해 시작할 수 없어요. 새로고침해 주세요.");
  expect(err).toHaveBeenCalled();
  err.mockRestore();
});

it("A23: 새 창으로 여는 링크는 모두 화면 읽기용 '(새 창)'을 가진다(결과·출처 화면)", async () => {
  const w = await ready();
  await submitAndWait(w);
  const blanks = w.findAll('a[target="_blank"]');
  expect(blanks.length).toBeGreaterThan(1);
  for (const a of blanks) expect(a.find(".sr").text()).toContain("(새 창)");
  wrapper!.unmount();
  history.pushState({}, "", "/attributions");
  try {
    wrapper = mount(App, { attachTo: document.body });
    const links = wrapper.findAll('a[target="_blank"]');
    expect(links.length).toBeGreaterThan(5);
    expect(wrapper.text()).toContain("도보 경로, 신고된 장소의 영업 여부 확인"); // D-068: 영업 확인은 신고된 장소만
    for (const a of links) expect(a.find(".sr").text()).toContain("(새 창)");
  } finally { history.pushState({}, "", "/"); }
});

it.each([["/privacy", "개인정보처리방침 · AI 여행 루트"], ["/terms", "이용약관 · AI 여행 루트"], ["/attributions", "출처·라이선스 · AI 여행 루트"]])(
  "A29·A30·A23: %s 탭 제목은 화면별, 표 칸은 키보드로 닿는 이름 있는 영역, 외부 링크는 새 창 알림", (path, title) => {
    history.pushState({}, "", path);
    try {
      wrapper = mount(App, { attachTo: document.body });
      expect(document.title).toBe(title);
      for (const t of wrapper.findAll(".table-wrap")) {
        expect(t.attributes("tabindex")).toBe("0");
        expect(t.attributes("role")).toBe("region");
        expect(t.attributes("aria-label")).toMatch(/표$/);
      }
      for (const a of wrapper.findAll('a[target="_blank"]')) expect(a.find(".sr").text()).toContain("(새 창)");
    } finally { history.pushState({}, "", "/"); document.title = "AI 여행 루트"; }
  });

it("A25: 열린 조건 질문은 Esc로 접히고 초점은 그 줄로 돌아간다", async () => {
  const w = await ready();
  await row(w, "기간").trigger("click");
  const q = await vi.waitFor(() => w.get('[data-testid="question"]'));
  await q.trigger("keydown", { key: "Escape" });
  expect(w.find('[data-testid="question"]').exists()).toBe(false);
  expect(document.activeElement).toBe(row(w, "기간").element);
  expect(row(w, "기간").attributes("aria-expanded")).toBe("false");
});

it("결과 바닥: 장소 정보 안내 문구가 [개인정보처리방침] 바로 뒤 같은 바닥 줄에 있다(2026-12-09 민규)", async () => {
  const w = await ready();
  await submitAndWait(w);
  const foot = w.get('[data-testid="result-footer"]');
  const privacy = foot.get('[data-testid="privacy-link"]').element;
  const sources = foot.get('[data-testid="sources"]');
  expect(sources.element.tagName).toBe("SPAN"); // 따로 떨어진 문단이 아니라 같은 줄에 이어짐
  expect(privacy.compareDocumentPosition(sources.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(sources.text()).toContain("장소 정보: 위키보이지(CC BY-SA 4.0, 변경함)");
  expect(sources.text()).toContain("\"추정\"으로 표시해요.");
});

it.each([
  ["attributions-link", "출처·라이선스", '[data-testid="attributions"]'],
  ["terms-link", "이용약관", '[data-testid="legal"]'],
  ["privacy-link", "개인정보처리방침", '[data-testid="legal"]'],
])("결과 바닥 %s는 페이지를 바꾸지 않고 팝업으로 연다(X로 닫으면 누른 링크로 초점)", async (id, title, body) => {
  const w = await ready();
  await submitAndWait(w);
  await w.get('[data-testid="pick"]').trigger("click"); // 고른 카드가 팝업 뒤에도 남는지 본다
  const pressed = () => w.findAll('[data-testid="pick"]').map((b) => b.attributes("aria-pressed"));
  const before = pressed();
  expect(before).toContain("true");
  const link = w.get(`[data-testid="result-footer"] [data-testid="${id}"]`);
  (link.element as HTMLElement).focus();
  const ev = new MouseEvent("click", { bubbles: true, cancelable: true });
  link.element.dispatchEvent(ev);
  await flushPromises();
  expect(ev.defaultPrevented).toBe(true); // 주소 이동 없음
  const dlg = w.get('[data-testid="doc-dialog"]');
  expect(dlg.attributes("open")).toBeDefined();
  expect(dlg.attributes("aria-label")).toBe(title);
  expect(dlg.find(body).exists()).toBe(true);
  expect(dlg.find('[data-testid="home"]').exists()).toBe(false); // 팝업 안에는 돌아가기 링크 없음
  expect(w.find('[data-testid="result"]').exists()).toBe(true);
  await dlg.get('[data-testid="doc-close"]').trigger("click");
  await flushPromises();
  expect(dlg.attributes("open")).toBeUndefined();
  expect(document.activeElement).toBe(link.element);
  expect(pressed()).toEqual(before);
});

it("문서 팝업: 바깥(창 바탕)을 누르면 닫히고 창 안을 누르면 닫히지 않는다", async () => {
  const w = await ready();
  await submitAndWait(w);
  await w.get('[data-testid="result-footer"] [data-testid="terms-link"]').trigger("click");
  const dlg = w.get('[data-testid="doc-dialog"]');
  await dlg.get('[data-testid="legal"] h3').trigger("click");
  expect(dlg.attributes("open")).toBeDefined();
  await dlg.get('[data-testid="legal"] h3').trigger("pointerdown"); // 글을 고르다 바깥에서 손을 떼면 닫지 않음
  await dlg.trigger("click");
  expect(dlg.attributes("open")).toBeDefined();
  await dlg.trigger("pointerdown"); // 대상이 dialog 자신 = 바깥 어두운 영역
  await dlg.trigger("click");
  await flushPromises();
  expect(dlg.attributes("open")).toBeUndefined();
});

it("문서 팝업 안의 /privacy 같은 내부 링크는 팝업 내용만 바꾼다", async () => {
  const w = await ready();
  await submitAndWait(w);
  await w.get('[data-testid="result-footer"] [data-testid="terms-link"]').trigger("click");
  const dlg = w.get('[data-testid="doc-dialog"]');
  const ev = new MouseEvent("click", { bubbles: true, cancelable: true });
  dlg.get('[data-testid="legal"] a[href="/privacy"]').element.dispatchEvent(ev); // 이용약관 정본 안의 링크
  await flushPromises();
  expect(ev.defaultPrevented).toBe(true);
  expect(dlg.attributes("aria-label")).toBe("개인정보처리방침");
  await vi.waitFor(() => expect(document.activeElement).toBe(dlg.get(".doc-body").element)); // 누른 링크가 사라져도 초점은 창 안에
});

it("메인 화면 바닥 링크도 팝업으로 연다(대기 화면도 같은 바닥, 민규 2026-12-09 '전 화면')", async () => {
  const w = await ready();
  const link = w.get('footer.ft [data-testid="terms-link"]');
  const ev = new MouseEvent("click", { bubbles: true, cancelable: true });
  link.element.dispatchEvent(ev);
  await flushPromises();
  expect(ev.defaultPrevented).toBe(true);
  const dlg = w.get('[data-testid="doc-dialog"]');
  expect(dlg.attributes("open")).toBeDefined();
  expect(dlg.attributes("aria-label")).toBe("이용약관");
  expect(w.find('[data-testid="submit"]').exists()).toBe(true); // 조건 화면 그대로
});

it("추천 범위 지도: 권역 목록의 포함 값을 바꾸면 칠한 곳과 글이 함께 바뀐다", async () => {
  const { default: CoverageMap } = await import("../src/CoverageMap.vue");
  const { COVERAGE_REGIONS } = await import("@ai-travel/core");
  const painted = (w: VueWrapper) => w.findAll(".cov-region.on").map((p) => p.attributes("data-region"));
  const all = mount(CoverageMap);
  expect(all.findAll(".cov-region")).toHaveLength(8);
  expect(all.findAll(".cov-region").every((p) => (p.attributes("d") ?? "").startsWith("M"))).toBe(true); // 모든 권역에 그림이 있음
  // 기본: 장소 데이터가 있는 간사이만 칠함(민규 2026-12-09 "간사이만 칠하기")
  expect(painted(all)).toEqual(["kansai"]);
  expect(all.find("details").exists()).toBe(false); // 민규 2026-12-10: 접지 않고 항상 보임
  expect(all.find("summary").exists()).toBe(false);
  expect(all.get(".cov-title").text()).toContain("추천 범위: 간사이");
  expect(all.get(".cov-title").text()).not.toContain("권역");
  expect(all.get(".cov-title").text()).not.toContain("›");
  expect(all.get("svg").isVisible()).toBe(true);
  expect(all.get("[data-testid=coverage-detail]").text()).toContain("추천 범위: 간사이. 범위 밖: 홋카이도");
  expect(all.get(".cov-legend").text()).toContain("점선 = 범위 밖");
  for (const city of ["교토", "나라", "고베", "오사카"]) expect(all.text()).not.toContain(city); // D-072 ①
  expect(all.get("svg").attributes("aria-labelledby")).toBe("cov-detail"); // 그림은 글과 같은 내용으로 읽힘
  const one = mount(CoverageMap, { props: { regions: COVERAGE_REGIONS.map((r) => ({ ...r, included: true })) } });
  expect(painted(one)).toHaveLength(8);
  expect(one.get(".cov-title").text()).toContain("추천 범위: 간사이 등 8개 권역");
  expect(one.get(".cov-legend").text()).not.toContain("점선");
  all.unmount(); one.unmount();
});

// ── D-075 대기 화면: 한꺼번에 받은 장소를 시간 차를 두고 하나씩 띄움 ─────────────────

/** routes 요청에 손으로 이벤트를 흘려보내는 스트림(대기 화면에 머무름). */
function stubLiveStream() {
  let ctl: ReadableStreamDefaultController<Uint8Array> | undefined;
  const real = globalThis.fetch as unknown as (u: string, i?: RequestInit) => Promise<Response>;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url !== `${API}/api/routes`) return real(url, init);
    routeBodies.push(JSON.parse(init!.body as string));
    const body = new ReadableStream<Uint8Array>({ start(c) { ctl = c; } });
    return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  }));
  return {
    opened: () => !!ctl,
    send: (...events: { type: string }[]) => ctl!.enqueue(new TextEncoder().encode(
      events.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join(""))),
    close: () => ctl!.close(),
  };
}
const THREE = [place("pl_a", "도톤보리", "道頓堀", "sight"), place("pl_b", "구로몬 시장", "黒門市場", "food"),
  place("pl_c", "신세카이", "新世界", "sight")];
const shownNames = (w: VueWrapper) => w.findAll('[data-testid="places"] li:not(.wait) .pname').map((x) => x.text());

/** 가짜 타이머를 앞당기지 않고 스트림 읽기(약속)만 돌린다. vi.waitFor는 가짜 타이머일 때 시간을 앞당겨 간격 검사를 흐린다. */
async function settle(until: () => boolean) {
  for (let i = 0; i < 50 && !until(); i++) await flushPromises();
  expect(until()).toBe(true);
}
async function startWaiting() {
  const s = stubLiveStream();
  const w = await ready();
  await w.get('[data-testid="submit"]').trigger("click");
  await vi.waitFor(() => expect(s.opened()).toBe(true));
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  s.send({ type: "accepted", rec_id: "r1" } as never, { type: "stage", name: "selecting" } as never, ...THREE);
  await settle(() => shownNames(w).length === 1);
  return { w, s };
}

it("D-075: 장소 여러 개를 한꺼번에 받으면 시간 차를 두고 하나씩 보인다(시각·체류 없음)", async () => {
  const { w } = await startWaiting();
  expect(shownNames(w)[0]).toContain("도톤보리");
  expect(w.get('[data-testid="status"]').text()).toContain("1곳 도착");
  await vi.advanceTimersByTimeAsync(400);
  expect(shownNames(w)).toHaveLength(1);
  await vi.advanceTimersByTimeAsync(20);
  expect(shownNames(w)).toHaveLength(2);
  await vi.advanceTimersByTimeAsync(420);
  expect(shownNames(w).map((n) => n.slice(0, 4))).toEqual(["도톤보리", "구로몬 ", "신세카이"]);
  expect(w.get('[data-testid="status"]').text()).toContain("3곳 도착");
  expect(w.get('[data-testid="places"]').text()).not.toMatch(/\d{1,2}:\d{2}|\d+분/);
});

it("D-075: 연출 중에 done이 오면 기다리지 않고 결과에 모두 보인다", async () => {
  const { w, s } = await startWaiting();
  s.send({ type: "route", order: ["pl_a", "pl_b", "pl_c"], legs: [leg("start", "pl_a"), leg("pl_a", "pl_b"), leg("pl_b", "pl_c")] },
    { type: "done", rec_id: "r1", fallback: false } as never);
  s.close();
  await settle(() => w.find('[data-testid="result"]').exists());
  expect(w.findAll('[data-testid="place-card"]')).toHaveLength(3);
});

it("D-075: 연출 중에 멈추면(오류) 받은 장소를 바로 모두 보인다", async () => {
  const { w, s } = await startWaiting();
  s.send({ type: "error", code: "INTERNAL", hint: "" } as never);
  s.close();
  await settle(() => shownNames(w).length === 3);
});

it("D-075: 움직임 줄이기 설정이면 처음부터 모두 바로 보인다", async () => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce"), media: q, addEventListener() {}, removeEventListener() {} }));
  const s = stubLiveStream();
  const w = await ready();
  await w.get('[data-testid="submit"]').trigger("click");
  await vi.waitFor(() => expect(s.opened()).toBe(true));
  s.send({ type: "accepted", rec_id: "r1" } as never, ...THREE);
  await vi.waitFor(() => expect(shownNames(w)).toHaveLength(3));
});

it("M4(민규 2026-12-10 상세지도로 통일): 장소 A → 먼 B는 800ms linear로 곧장, B 핀을 가운데에 구글 줌 16 배율로", async () => {
  const calls: { frames: Keyframe[]; opts: KeyframeAnimationOptions }[] = [];
  const proto = HTMLElement.prototype as unknown as { animate?: unknown };
  const had = proto.animate;
  proto.animate = function (frames: Keyframe[], opts: KeyframeAnimationOptions) {
    calls.push({ frames, opts });
    return { cancel() {}, finish() {}, onfinish: null } as unknown as Animation;
  };
  // 이미지 줌 15, 틀 640×640(기본 크기) → 줌 16 = 2배
  const overlay = { zoom: 15, lines: [], pins: [
    { id: "a", label: "1", x: 60, y: 60, start: false }, { id: "b", label: "2", x: 400, y: 400, start: false },
  ] } as never;
  const m = mount(StaticMap, { attachTo: document.body, props: { src: "x.png", alt: "지도", overlay, focus: null } });
  try {
    await m.setProps({ focus: { kind: "place", id: "a" } });
    await m.setProps({ focus: { kind: "place", id: "b" } });
    const last = calls.at(-1)!;
    expect(last.opts.duration).toBe(800);
    expect(last.opts.easing).toBe("linear");
    expect(last.frames).toHaveLength(2); // 물러났다 들어가기 없음
    expect(String(last.frames[1].transform)).toBe("translate(-480px, -480px) scale(2)"); // 320 − 2×400(가장자리 핀은 이미지 밖이 안 보이게 묶임)
  } finally { m.unmount(); proto.animate = had; }
});

// ── P2: 이동 범위·걷기 적게·기준 도시, 완화 안내 ──
const qh = (w: VueWrapper) => w.get('[data-testid="question"] h2').text();
const opts = (w: VueWrapper) => w.findAll('[data-testid="question"] .opt:not(.walk)');

it("P2: 기본 조건으로 보내면 요청 본문에 range city · less_walking false · base_city auto가 들어간다", async () => {
  const w = await ready();
  await submitAndWait(w);
  expect(routeBodies[0]).toMatchObject({ range: "city", less_walking: false, base_city: "auto" });
  expect(w.get('[data-testid="route-cond"]').text()).toMatch(/ · 시내 곳곳$/);
  expect(w.find('[data-testid="relaxed"]').exists()).toBe(false);
});

it("P2: 이동 범위 줄 — 걷기 적게는 질문을 닫지 않고, 단계를 고르면 닫혀 기준 도시가 열린다", async () => {
  const w = await ready();
  expect(row(w, "이동 범위").text()).toContain("시내 곳곳");
  expect(row(w, "이동 범위").text()).toContain("· 기본");
  await row(w, "이동 범위").trigger("click");
  expect(qh(w)).toBe("얼마나 넓게 다닐까요?");
  const group = w.get('[data-testid="question"] [role="group"]');
  expect(group.attributes("aria-labelledby")).toBe("q");
  const walk = w.get('[data-testid="less-walking"]');
  expect(walk.text()).toContain("걷기 적게");
  expect(walk.text()).toContain("걷는 구간을 줄여서 찾아요.");
  expect(walk.attributes("aria-pressed")).toBe("false");
  await walk.trigger("click");
  expect(qh(w)).toBe("얼마나 넓게 다닐까요?"); // 닫히지 않음
  expect(w.get('[data-testid="less-walking"]').attributes("aria-pressed")).toBe("true");
  const steps = opts(w);
  expect(steps.map((o) => o.get(".a").text())).toEqual(["한 동네 위주", "시내 곳곳", "멀어도 괜찮아요"]);
  expect(steps.map((o) => o.get(".b").text())).toEqual([
    "한 동네 안 가까운 곳 위주로 다녀요.", "도시 안 여기저기를 오가요.", "이동이 길어져도 더 넓게 찾아요."]);
  expect(steps.map((o) => o.attributes("aria-pressed"))).toEqual(["false", "true", "false"]);
  for (const o of steps) expect(document.getElementById(o.attributes("aria-describedby")!)?.textContent).toBe(o.get(".b").text());
  await steps[0].trigger("click");
  expect(qh(w)).toBe("어디를 중심으로 찾을까요?"); // 다음 기본값 줄이 열림
  expect(row(w, "이동 범위").text()).toContain("한 동네 위주 · 걷기 적게");
  expect(row(w, "이동 범위").text()).not.toContain("· 기본");
  expect(row(w, "이동 범위").attributes("aria-expanded")).toBe("false");
});

it("P2: 기준 도시 줄 — 자동(기본)·오사카 상자, 고르면 요약이 바뀐다", async () => {
  const w = await ready();
  expect(row(w, "기준 도시").text()).toContain("자동 · 기본");
  await row(w, "기준 도시").trigger("click");
  expect(qh(w)).toBe("어디를 중심으로 찾을까요?");
  expect(w.get('[data-testid="question"] .opts').classes()).toContain("three");
  expect(opts(w).map((o) => o.get(".a").text())).toEqual(["자동", "오사카"]);
  expect(opts(w)[0].get(".b").text()).toBe("알아서 정해요.");
  expect(opts(w)[0].attributes("aria-pressed")).toBe("true");
  await opts(w)[1].trigger("click");
  expect(row(w, "기준 도시").text()).toContain("오사카");
  expect(row(w, "기준 도시").text()).not.toContain("기본");
  await row(w, "도시").trigger("click"); // 도시를 고르면 기준 도시는 자동으로 돌아간다(메인.md 3절)
  await opts(w)[0].trigger("click");
  expect(row(w, "기준 도시").text()).toContain("자동 · 기본");
});

it("D-080: 단일 루트 결과 — applied_note_tags가 있으면 route-cond 아래에 '반영됨' + 단서 배지, 없거나 빈 목록이면 그리지 않는다", async () => {
  doneExtra = { applied_note_tags: ["걷기 적게", "카페 포함"] };
  const w = await ready();
  await submitAndWait(w);
  const box = w.get('[data-testid="applied-note-tags"]');
  expect(box.attributes("role")).toBe("group");
  expect(box.attributes("aria-label")).toBe("입력 내용 반영");
  expect(box.get(".note-tags-label").text()).toBe("반영됨");
  expect(box.findAll(".note-tag").map((x) => x.text())).toEqual(["걷기 적게", "카페 포함"]);
  expect(box.find("button, a").exists()).toBe(false); // 누르는 곳이 아닌 정적 배지
  const html = w.get('[data-testid="result"]').html();
  expect(html.indexOf('data-testid="route-cond"')).toBeLessThan(html.indexOf('data-testid="applied-note-tags"'));
  expect(html.indexOf('data-testid="applied-note-tags"')).toBeLessThan(html.indexOf('data-testid="timeline"'));
  expect(box.text()).not.toMatch(/프롬프트|태그/);
});

it("D-080: applied_note_tags가 빈 목록이거나 없는 옛 응답이면 반영 단서 줄 자체가 없다", async () => {
  for (const extra of [{ applied_note_tags: [] }, {}]) {
    doneExtra = extra;
    const w = await ready();
    await submitAndWait(w);
    expect(w.find('[data-testid="applied-note-tags"]').exists()).toBe(false);
    expect(w.find(".note-tags-label").exists()).toBe(false);
    w.unmount();
  }
});

it("D-080 ②: 결과 카드 링크는 기본 44px, 마우스 기기(pointer: fine)에서만 24px·줄 간격 축소", () => {
  const css = readFileSync(resolve(process.cwd(), "src/App.vue"), "utf8").replace(/\r\n/g, "\n");
  expect(css).toMatch(/\n\.act \{[^}]*min-height: var\(--size-touch\);[^}]*white-space: nowrap;/);
  const fine = css.match(/@media \(pointer: fine\) \{([^@]*?)\n\}/)?.[1] ?? "";
  expect(fine).toMatch(/\.acts \{ gap: var\(--space-xxs\) var\(--space-md\); \}/);
  expect(fine).toMatch(/\.act \{ min-height: 24px; line-height: 1\.4; \}/);
});

it("P2: 한 동네 위주 + 걷기 적게 → 요청 본문과 결과 조건 요약 끝", async () => {
  const w = await ready();
  await row(w, "이동 범위").trigger("click");
  await w.get('[data-testid="less-walking"]').trigger("click");
  await opts(w)[0].trigger("click");
  await submitAndWait(w);
  expect(routeBodies[0]).toMatchObject({ range: "near", less_walking: true, base_city: "auto" });
  expect(w.get('[data-testid="route-cond"]').text()).toMatch(/ · 관광지, 맛집 · 한 동네 위주 · 걷기 적게$/);
});

it("P2: done.relaxed가 빈 목록이거나 없으면 완화 안내 상자가 없다", async () => {
  doneExtra = { relaxed: [] };
  const w = await ready();
  await submitAndWait(w);
  expect(w.find('[data-testid="relaxed"]').exists()).toBe(false);
});

it("P2: relaxed [\"radius\"] → 제목 '찾는 범위를 넓혔어요', 본문 한 줄에 고른 단계 이름, 파란 안내 띠·role=status·초점 이동 없음", async () => {
  doneExtra = { relaxed: ["radius"] };
  const w = await ready();
  await row(w, "이동 범위").trigger("click");
  await opts(w)[0].trigger("click");
  await submitAndWait(w);
  const box = w.get('[data-testid="relaxed"]');
  expect(box.attributes("role")).toBe("status");
  expect(box.classes()).toContain("notice");
  expect(box.classes()).not.toContain("warn");
  expect(box.get(".notice-head").text()).toBe("안내");
  expect(box.get(".notice-title").text()).toBe("찾는 범위를 넓혔어요");
  expect(box.findAll("li").map((l) => l.text())).toEqual(["'한 동네 위주' 안에서는 맞는 곳이 모자라 조금 더 넓게 골랐어요."]);
  expect(box.element.contains(document.activeElement)).toBe(false);
  expect(box.text()).not.toMatch(/죄송|아쉽게도|완화/);
  // 머리 조건 요약 바로 아래, 타임라인 위
  const html = w.get('[data-testid="result"]').html();
  expect(html.indexOf('data-testid="route-cond"')).toBeLessThan(html.indexOf('data-testid="relaxed"'));
  expect(html.indexOf('data-testid="relaxed"')).toBeLessThan(html.indexOf('data-testid="timeline"'));
});

it("P2: relaxed [radius, count] + 장소 2곳 → 제목 '2곳으로 골랐어요', 본문 2줄(범위 줄 먼저), [조건 바꾸기]는 조건 화면으로", async () => {
  doneExtra = { relaxed: ["radius", "count"], fallback: true };
  const w = await ready();
  await submitAndWait(w);
  const box = w.get('[data-testid="relaxed"]');
  expect(box.get(".notice-title").text()).toBe("2곳으로 골랐어요");
  expect(box.findAll("li").map((l) => l.text())).toEqual([
    "'시내 곳곳' 안에서는 맞는 곳이 모자라 조금 더 넓게 골랐어요.", "조건에 맞는 곳이 모자라 평소보다 적게 골랐어요."]);
  const html = w.get('[data-testid="result"]').html(); // "AI 없이" 상자가 위, 완화 안내가 아래
  expect(html.indexOf('data-testid="fallback"')).toBeLessThan(html.indexOf('data-testid="relaxed"'));
  await box.get('[data-testid="relaxed-back"]').trigger("click");
  expect(w.find('[data-testid="cond-row"]').exists()).toBe(true);
});

// ── P4: 꼭 갈 곳 줄(메인.md 3절) · 시작점 자동 선택 · 결과의 꼭 갈 곳 안내(결과.md 5절) ─────────────────

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const mvInput = (w: VueWrapper) => w.get('[data-testid="mv-input"]');
const mvOpts = (w: VueWrapper) => w.findAll('[data-testid="mv-option"]');
const mvChips = (w: VueWrapper) => w.findAll('[data-testid="mv-chip"]');
const mvStatus = (w: VueWrapper) => w.get('[data-testid="mv-status"]').text();
const mvMsg = (w: VueWrapper) => w.find('[data-testid="mv-msg"]');
async function openMust(w: VueWrapper) {
  await row(w, "꼭 갈 곳").trigger("click");
  await vi.waitFor(() => expect(document.activeElement).toBe(w.get('[data-testid="question"] h2').element)); // M3: 초점은 질문 제목으로
  return mvInput(w);
}
/** 검색어를 치고 디바운스(250ms)가 지나 결과 또는 안내가 나올 때까지 기다린다. */
async function search(w: VueWrapper, q: string) {
  await mvInput(w).setValue(q);
  await vi.waitFor(() => expect(searchCalls.at(-1)?.q).toBe(q));
  await vi.waitFor(() => expect(mvOpts(w).length > 0 || !!mvMsg(w).exists()).toBe(true));
}
const pickOpt = (w: VueWrapper, n: number) => mvOpts(w)[n].trigger("click");

it("P4 꼭 갈 곳: 줄을 열면 질문 제목으로 초점이 가고, 입력칸은 콤보박스 속성을 갖고 칩·결과는 없다", async () => {
  const w = await ready();
  const input = await openMust(w);
  expect(qh(w)).toBe("꼭 가고 싶은 곳이 있나요?");
  expect(w.get('[data-testid="question"] [role="group"]').attributes("aria-labelledby")).toBe("q");
  expect(input.attributes()).toMatchObject({
    role: "combobox", "aria-label": "꼭 갈 곳 장소 이름 검색", "aria-autocomplete": "list", "aria-expanded": "false",
    "aria-controls": "mv-list", placeholder: "장소 이름으로 찾기", maxlength: "50",
  });
  expect(input.attributes("aria-activedescendant")).toBeUndefined();
  expect(mvChips(w)).toHaveLength(0);
  expect(mvOpts(w)).toHaveLength(0);
  expect(row(w, "기간").exists()).toBe(true);
  expect(w.findAll('[data-testid="cond-row"]')).toHaveLength(7); // 열린 줄 하나가 질문으로 바뀌어 접힌 줄 7개 + 질문
});

it("P4 꼭 갈 곳: 250ms 디바운스 뒤 한 번만 요청(도시 코드), 공백만이면 요청 없음, 결과는 이름 + '테마 · 지역'", async () => {
  const w = await ready();
  await openMust(w);
  await mvInput(w).setValue("  ");
  await sleep(350);
  expect(searchCalls).toHaveLength(0);

  await mvInput(w).setValue("도");
  await mvInput(w).setValue("도톤");
  await mvInput(w).setValue("도톤보리"); // 빠르게 이어 쳐도 마지막 한 번만
  await sleep(120);
  expect(searchCalls).toHaveLength(0); // 250ms 전에는 안 보냄
  await vi.waitFor(() => expect(mvOpts(w)).toHaveLength(1));
  expect(searchCalls.map((c) => [c.city, c.q])).toEqual([["osaka", "도톤보리"]]);
  const o = mvOpts(w)[0];
  expect(o.attributes("role")).toBe("option");
  expect(o.attributes("aria-selected")).toBe("false");
  expect(o.get(".mv-opt-name").text()).toBe("도톤보리");
  expect(o.get(".mv-opt-sub").text()).toBe("관광지 · 난바");
  expect(o.text()).not.toContain("道頓堀"); // name_local은 안 보임
  const list = w.get('[role="listbox"]');
  expect(list.attributes()).toMatchObject({ "aria-multiselectable": "true", "aria-label": "검색 결과", id: "mv-list" });
  expect(mvInput(w).attributes("aria-expanded")).toBe("true");
  expect(mvStatus(w)).toBe("검색 결과 1곳");
  expect(w.get('[data-testid="mv-status"]').attributes("role")).toBe("status");
});

it("P4 꼭 갈 곳: 지역이 없으면 테마만, 같은 도시·검색어는 메모리에서 다시 쓴다", async () => {
  const w = await ready();
  await openMust(w);
  await search(w, "전체");
  expect(mvOpts(w).map((o) => o.get(".mv-opt-sub").text())).toEqual(["관광지 · 난바", "맛집 · 닛폰바시", "관광지", "카페 · 기타하마"]);
  await mvInput(w).setValue("도톤");
  await vi.waitFor(() => expect(mvOpts(w)).toHaveLength(1));
  await mvInput(w).setValue("전체"); // 같은 검색어를 다시: 요청 없이 메모리에서
  await vi.waitFor(() => expect(mvOpts(w)).toHaveLength(4));
  expect(searchCalls.map((c) => c.q)).toEqual(["전체", "도톤"]);
});

it("P4 꼭 갈 곳: 고르면 칩으로 올라가고 입력칸 초점·결과·질문은 그대로, 접힌 줄과 요청 본문에 반영된다", async () => {
  const w = await ready();
  await openMust(w);
  await search(w, "전체");
  mvInput(w).element.focus();
  await mvOpts(w)[0].trigger("mousedown"); // 항목을 눌러도 입력칸 초점을 잃지 않게(기본 동작 취소)
  expect((mvOpts(w)[0].element.dispatchEvent(new MouseEvent("mousedown", { cancelable: true, bubbles: true })))).toBe(false);
  await pickOpt(w, 0);
  expect(mvStatus(w)).toBe("도톤보리, 꼭 갈 곳에 넣었어요. (1/3)");
  const chips = mvChips(w);
  expect(chips.map((c) => c.get(".mv-chip-name").text())).toEqual(["도톤보리"]);
  expect(w.get('[aria-label="고른 꼭 갈 곳"]').attributes("role")).toBe("group");
  expect(chips[0].get("button").attributes("aria-label")).toBe("도톤보리 빼기");
  expect(mvOpts(w)).toHaveLength(4); // 결과 목록은 그대로
  expect(mvOpts(w)[0].attributes("aria-selected")).toBe("true");
  expect(mvOpts(w)[0].text()).toContain("✓ 선택됨");
  expect(mvOpts(w)[1].attributes("aria-selected")).toBe("false");
  expect(w.find('[data-testid="question"]').exists()).toBe(true); // 질문은 닫히지 않음
  await pickOpt(w, 0); // 이미 고른 항목은 반응 없음
  expect(mvChips(w)).toHaveLength(1);
  await pickOpt(w, 1);
  expect(mvChips(w).map((c) => c.get(".mv-chip-name").text())).toEqual(["도톤보리", "구로몬 시장"]); // 고른 순서

  await row(w, "기간").trigger("click"); // 질문을 옮기면 접힌 줄에 요약
  expect(row(w, "꼭 갈 곳").text()).toContain("도톤보리 외 1곳");
  expect(row(w, "꼭 갈 곳").text()).not.toContain("기본");
  expect(row(w, "꼭 갈 곳").get(".mv-val-name").text()).toBe("도톤보리");
  await submitAndWait(w);
  expect(routeBodies[0]).toMatchObject({ must_visit: ["pl_dt", "pl_km"] });
});

it("P4 꼭 갈 곳: 하나만 고르면 접힌 줄은 그 이름 하나", async () => {
  const w = await ready();
  await openMust(w);
  await search(w, "보리");
  await pickOpt(w, 0);
  await row(w, "기간").trigger("click");
  expect(row(w, "꼭 갈 곳").text()).toBe("꼭 갈 곳도톤보리›");
  expect(row(w, "꼭 갈 곳").find(".mv-val-more").exists()).toBe(false);
});

it("P4 꼭 갈 곳: 3곳 상한 — 항목은 aria-disabled, 안내 한 줄, 3번째 직후엔 넣음 문구만 읽고 상한에서 누르면 상한 문구를 읽는다", async () => {
  const w = await ready();
  await openMust(w);
  await search(w, "전체");
  await pickOpt(w, 0);
  await pickOpt(w, 1);
  expect(mvMsg(w).exists()).toBe(false);
  await pickOpt(w, 2);
  expect(mvStatus(w)).toBe("우메다 공중정원, 꼭 갈 곳에 넣었어요. (3/3)"); // 상한 문구는 읽지 않음
  expect(mvMsg(w).text()).toBe("3곳까지 고를 수 있어요. 더 고르려면 하나를 빼 주세요."); // 보이는 안내
  expect(mvMsg(w).attributes("role")).toBeUndefined(); // 보이는 안내에는 role 없음(알림은 숨은 status 한 곳)
  expect(mvOpts(w).map((o) => o.attributes("aria-disabled"))).toEqual([undefined, undefined, undefined, "true"]);
  await pickOpt(w, 3);
  expect(mvChips(w)).toHaveLength(3);
  expect(mvStatus(w)).toBe("3곳까지 고를 수 있어요. 더 고르려면 하나를 빼 주세요.");
  expect(w.findAll('[role="status"]').filter((s) => s.text() === mvMsg(w).text())).toHaveLength(1); // 같은 문구를 읽는 곳은 하나

  await mvChips(w)[0].get("button").trigger("click"); // 하나 빼면 다시 고를 수 있고 안내가 사라진다
  expect(mvMsg(w).exists()).toBe(false);
  expect(mvOpts(w).some((o) => o.attributes("aria-disabled"))).toBe(false);
  await pickOpt(w, 3);
  expect(mvChips(w)).toHaveLength(3);
});

it("P4 꼭 갈 곳: 칩 ×로 빼면 알림과 함께 초점이 다음 칩 × → 앞 칩 × → 입력칸 순으로 간다", async () => {
  const w = await ready();
  await openMust(w);
  await search(w, "전체");
  for (const n of [0, 1, 2]) await pickOpt(w, n);
  const xs = () => w.findAll('[data-testid="mv-chip-x"]');
  await xs()[1].trigger("click");
  expect(mvStatus(w)).toBe("구로몬 시장, 꼭 갈 곳에서 뺐어요. (2/3)");
  await vi.waitFor(() => expect(document.activeElement).toBe(xs()[1].element)); // 다음 칩(우메다)의 ×
  expect(xs()[1].attributes("aria-label")).toBe("우메다 공중정원 빼기");
  await xs()[1].trigger("click"); // 마지막 칩을 뺌 → 앞 칩 ×
  await vi.waitFor(() => expect(document.activeElement).toBe(xs()[0].element));
  expect(xs()[0].attributes("aria-label")).toBe("도톤보리 빼기");
  await xs()[0].trigger("click"); // 칩이 없어짐 → 검색 입력칸
  await vi.waitFor(() => expect(document.activeElement).toBe(mvInput(w).element));
  expect(mvChips(w)).toHaveLength(0);
  expect(w.find('[data-testid="question"]').exists()).toBe(true); // 질문은 아직 열려 있음
});

it("P4 꼭 갈 곳: 키보드 — ↓↑로 항목을 옮기고(끝에서 멈춤) Enter로 고르며 폼은 제출되지 않고, Esc는 목록 → 질문 순으로 닫는다", async () => {
  const w = await ready();
  const input = await openMust(w);
  await search(w, "전체");
  input.element.focus();
  expect(input.attributes("aria-activedescendant")).toBeUndefined(); // 타이핑 직후엔 활성 항목 없음
  await input.trigger("keydown", { key: "Enter" }); // 활성 항목이 없으면 아무 일도 없음
  expect(mvChips(w)).toHaveLength(0);
  expect(routeBodies).toHaveLength(0);

  await input.trigger("keydown", { key: "ArrowDown" });
  expect(input.attributes("aria-activedescendant")).toBe("mv-opt-0");
  await input.trigger("keydown", { key: "ArrowDown" });
  await input.trigger("keydown", { key: "ArrowDown" });
  await input.trigger("keydown", { key: "ArrowDown" });
  await input.trigger("keydown", { key: "ArrowDown" }); // 맨 끝에서 멈춤(돌지 않음)
  expect(input.attributes("aria-activedescendant")).toBe("mv-opt-3");
  await input.trigger("keydown", { key: "ArrowUp" });
  expect(input.attributes("aria-activedescendant")).toBe("mv-opt-2");
  await input.trigger("keydown", { key: "Enter" });
  expect(mvChips(w).map((c) => c.get(".mv-chip-name").text())).toEqual(["우메다 공중정원"]);
  expect(routeBodies).toHaveLength(0); // Enter로 제출되지 않음

  await input.trigger("keydown", { key: "Escape" }); // 목록이 열려 있으면 목록만 닫고 입력 글자는 그대로
  expect(mvOpts(w)).toHaveLength(0);
  expect(input.attributes("aria-expanded")).toBe("false");
  expect((input.element as HTMLInputElement).value).toBe("전체");
  expect(w.find('[data-testid="question"]').exists()).toBe(true);
  await input.trigger("keydown", { key: "ArrowDown" }); // 화살표로 다시 열린다
  expect(mvOpts(w)).toHaveLength(4);
  await input.trigger("keydown", { key: "Escape" });
  await input.trigger("keydown", { key: "Escape" }); // 이미 닫혀 있으면 질문을 접고 초점은 이 줄로
  expect(w.find('[data-testid="question"]').exists()).toBe(false);
  expect(document.activeElement).toBe(row(w, "꼭 갈 곳").element);
  expect(row(w, "꼭 갈 곳").attributes("aria-expanded")).toBe("false");
  expect(row(w, "꼭 갈 곳").text()).toContain("우메다 공중정원");
});

it("P4 꼭 갈 곳: 칩 ×에서 Esc는 질문을 접고 초점을 이 줄로 돌린다", async () => {
  const w = await ready();
  await openMust(w);
  await search(w, "보리");
  await pickOpt(w, 0);
  await w.get('[data-testid="mv-chip-x"]').trigger("keydown", { key: "Escape" });
  expect(w.find('[data-testid="question"]').exists()).toBe(false);
  expect(document.activeElement).toBe(row(w, "꼭 갈 곳").element);
});

it("P4 꼭 갈 곳: 결과 0건이면 검색어를 넣은 안내 한 줄(알림도 같은 문구), 오류면 사과 없는 안내이고 [루트 만들기]는 막지 않는다", async () => {
  const w = await ready();
  await openMust(w);
  await search(w, "없는곳");
  const empty = "'없는곳'에 맞는 등록된 장소가 없어요. 이름을 짧게 쓰거나 다르게 써 보세요.";
  expect(mvMsg(w).text()).toBe(empty);
  expect(mvStatus(w)).toBe(empty);
  expect(mvOpts(w)).toHaveLength(0);
  expect(mvInput(w).attributes("aria-expanded")).toBe("false");

  searchHandler = () => new Response("busy", { status: 429 }); // 429·네트워크·서버 오류는 같은 안내
  await search(w, "오류");
  const err = "장소를 불러오지 못했어요. 잠시 뒤 다시 입력해 주세요.";
  expect(mvMsg(w).text()).toBe(err);
  expect(mvStatus(w)).toBe(err);
  expect(w.get('[data-testid="submit"]').attributes("disabled")).toBeUndefined();
  searchHandler = defaultSearch; // 재시도 버튼 없이 다음 입력이 새 요청
  await search(w, "보리");
  expect(mvMsg(w).exists()).toBe(false);
  expect(mvOpts(w)).toHaveLength(1);
  searchHandler = () => { throw new TypeError("network"); };
  await search(w, "네트워크");
  expect(mvMsg(w).text()).toBe(err);
});

it("P4 꼭 갈 곳: 새 입력이 오면 이전 요청을 취소하고 늦게 온 옛 응답은 버린다", async () => {
  const w = await ready();
  await openMust(w);
  let finishFirst!: (r: Response) => void;
  searchHandler = (q) => (q === "첫번째" ? new Promise<Response>((r) => { finishFirst = r; }) : defaultSearch(q));
  await mvInput(w).setValue("첫번째");
  await vi.waitFor(() => expect(searchCalls).toHaveLength(1));
  await sleep(0);
  expect(w.find('[data-testid="mv-loading"]').text()).toBe("찾는 중…"); // ② 검색 중(알리지 않음)
  expect(w.get('[data-testid="mv-loading"]').attributes("role")).toBeUndefined();
  await search(w, "보리");
  expect(searchCalls[0].signal?.aborted).toBe(true);
  finishFirst(new Response(JSON.stringify([PLACES[3]]), { status: 200 })); // 늦게 온 옛 응답
  await sleep(50);
  expect(mvOpts(w).map((o) => o.get(".mv-opt-name").text())).toEqual(["도톤보리"]);
  expect(w.find('[data-testid="mv-loading"]').exists()).toBe(false);
});

it("P4 꼭 갈 곳: 한글 조합 중에는 요청하지 않고 조합이 끝난 뒤에 보낸다", async () => {
  const w = await ready();
  await openMust(w);
  const input = mvInput(w);
  await input.trigger("compositionstart");
  await input.setValue("도톤");
  await sleep(350);
  expect(searchCalls).toHaveLength(0);
  await input.trigger("compositionend");
  await vi.waitFor(() => expect(searchCalls.map((c) => c.q)).toEqual(["도톤"]));
});

it("P4 꼭 갈 곳: 입력칸에 글자만 있고 고르지 않은 것은 제출에서 무시된다(안내 없음)", async () => {
  const w = await ready();
  await openMust(w);
  await mvInput(w).setValue("도톤보리");
  await submitAndWait(w);
  expect(routeBodies[0]).toMatchObject({ must_visit: [] });
  expect(w.find('[data-testid="mv-msg"]').exists()).toBe(false);
});

it("P4 꼭 갈 곳: 고른 곳은 조건 화면을 나갔다 와도 남고, 도시를 바꾸면 칩을 비우고 안내한다(기준 도시는 영향 없음)", async () => {
  CITIES.push({ code: "tokyo", name_ko: "도쿄", bbox: CITIES[0].bbox, start_points: {} });
  try {
    const w = await ready();
    await openMust(w);
    await search(w, "보리");
    await pickOpt(w, 0);
    await row(w, "기준 도시").trigger("click"); // 기준 도시를 바꿔도 꼭 갈 곳은 그대로
    await opts(w)[1].trigger("click");
    expect(row(w, "꼭 갈 곳").text()).toContain("도톤보리");
    expect(w.find('[data-testid="mv-cleared"]').exists()).toBe(false);
    await submitAndWait(w);
    await w.get('[data-testid="back"]').trigger("click"); // 조건 바꾸기 → 고른 곳이 남아 있다
    expect(row(w, "꼭 갈 곳").text()).toContain("도톤보리");

    await row(w, "도시").trigger("click");
    await opts(w)[1].trigger("click"); // 도쿄
    expect(row(w, "꼭 갈 곳").text()).toContain("없음");
    expect(w.get('[data-testid="mv-cleared"]').text()).toBe("도시를 바꿔서 꼭 갈 곳을 비웠어요.");
    expect(w.get('[data-testid="mv-cleared"]').attributes("role")).toBeUndefined();
    expect(mvStatus(w)).toBe("도시를 바꿔서 꼭 갈 곳을 비웠어요.");
    await row(w, "기간").trigger("click"); // 다른 조건을 바꾸면 사라진다
    await w.get('[data-testid="opt-half"]').trigger("click");
    expect(w.find('[data-testid="mv-cleared"]').exists()).toBe(false);
    await submitAndWait(w);
    expect(routeBodies.at(-1)).toMatchObject({ city: "tokyo", must_visit: [] });
  } finally { CITIES.pop(); }
});

it("P4 꼭 갈 곳: 고른 것이 없을 때 도시를 바꿔도 비움 안내는 없다", async () => {
  CITIES.push({ code: "tokyo", name_ko: "도쿄", bbox: CITIES[0].bbox, start_points: {} });
  try {
    const w = await ready();
    await row(w, "도시").trigger("click");
    await opts(w)[1].trigger("click");
    expect(w.find('[data-testid="mv-cleared"]').exists()).toBe(false);
    expect(mvStatus(w)).toBe("");
  } finally { CITIES.pop(); }
});

it("P4 꼭 갈 곳: 줄 값이 길어도 이름만 말줄임이고 '외 N곳'·라벨은 줄지 않는 구조(375 넘침 방지)", async () => {
  PLACES.push({ id: "pl_long", name_ko: "아주아주아주아주아주아주아주아주아주아주 긴 이름의 장소", name_local: "長", theme: "sight", area: null });
  try {
    const w = await ready();
    await openMust(w);
    await search(w, "전체");
    await pickOpt(w, 4);
    await pickOpt(w, 0);
    expect(w.get(".mv-chip-name").text()).toContain("아주아주");
    await row(w, "기간").trigger("click");
    const r = row(w, "꼭 갈 곳");
    expect(r.get(".mv-val-name").text()).toContain("아주아주");
    expect(r.get(".mv-val-more").text()).toBe("외 1곳");
    expect(r.attributes("aria-expanded")).toBe("false");
  } finally { PLACES.pop(); }
});

const isoWeekday = (ymd: string) => {
  const [y, m, d] = ymd.split("-").map(Number);
  return ((new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7) + 1;
};
const notices = (w: VueWrapper) => w.findAll(".panel-scroll > .notice").map((n) => n.attributes("data-testid"));

it("P4 결과: 서버가 고른 출발점이 순서표 맨 앞 줄·조건 요약·지도 설명에 나온다", async () => {
  const w = await ready();
  await submitAndWait(w);
  expect(w.get('[data-testid="start-row"]').text()).toContain("난바");
  expect(w.get('[data-testid="start-row"]').text()).toContain("출발");
  expect(w.get('[data-testid="route-cond"]').text()).toContain(" · 난바 출발 · ");
  expect(w.findAll('[data-testid="timeline"] > li')[0].attributes("data-testid")).toBe("start-row");
});

it("P4 결과: 출발점이 없으면(start null) 출발 줄·요약의 출발 칸이 없고 첫 장소가 1번이다", async () => {
  routeExtra = { start: null, legs: [leg("pl_a", "pl_b")] };
  const w = await ready();
  await submitAndWait(w);
  expect(w.find('[data-testid="start-row"]').exists()).toBe(false);
  expect(w.get('[data-testid="route-cond"]').text()).not.toContain("출발");
  expect(w.get('[data-testid="route-cond"]').text()).toMatch(/ · 하루 · 관광지, 맛집 · 시내 곳곳$/);
  const nos = w.findAll('[data-testid="timeline"] .stopno').map((n) => n.text());
  expect(nos).toEqual(["1", "2"]);
  expect(w.findAll('[data-testid="place-card"]')).toHaveLength(2);
  expect(w.findAll('[data-testid="leg"]')).toHaveLength(1);
});

it("P4 결과: 정적 지도 출발 핀 말풍선은 '{이름} 출발', start null이면 출발 핀이 없고 지도 설명도 출발을 말하지 않는다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  let w = await ready();
  await submitAndWait(w);
  const startPin = w.findAll('[data-testid="static-pin"][aria-hidden="true"]');
  expect(startPin).toHaveLength(1);
  expect(startPin[0].get("title").text()).toBe("난바 출발");
  expect(w.get('[data-testid="static-map"]').attributes("alt")).toBe("루트 지도: 난바 출발, 2곳을 번호 순서로 연결");
  w.unmount();

  routeExtra = { start: null, legs: [leg("pl_a", "pl_b")] };
  w = await ready();
  await submitAndWait(w);
  expect(w.findAll('[data-testid="static-pin"]')).toHaveLength(2); // 번호 핀만
  expect(w.find('[data-testid="static-pin"][aria-hidden="true"]').exists()).toBe(false);
  expect(w.get('[data-testid="static-map"]').attributes("alt")).toBe("루트 지도: 2곳을 번호 순서로 연결");
});

it("P4 결과: 상세 지도는 출발점 좌표와 이름을 받고, 없으면 null로 그린다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "test-map-id");
  maps.routes = [];
  await submitAndWait(await ready());
  await toggle(wrapper!).trigger("click");
  await vi.waitFor(() => expect(maps.routes.length).toBe(1));
  expect(maps.routes[0]).toEqual([{ lat: 34.6662, lng: 135.5013 }, "난바"]);
});

it("P4 결과: 꼭 갈 곳 안내 띠 — 못 찾음 1곳은 문단 한 줄과 [조건 바꾸기], 휴무 1곳은 날짜가 같으면 'M/D(요일) 휴무'", async () => {
  const wd = isoWeekday(defaultTripDate());
  const [, m, d] = defaultTripDate().split("-").map(Number);
  doneExtra = { must_visit_unmatched: ["없는곳"], must_visit_closed: [{ id: "pl_b", name_ko: "구로몬 시장", weekday: wd }] };
  const w = await ready();
  await submitAndWait(w);
  const un = w.get('[data-testid="mv-unmatched"]');
  expect(un.attributes("role")).toBe("status");
  expect(un.get(".notice-head").text()).toBe("안내");
  expect(un.get(".notice-title").text()).toBe("꼭 갈 곳을 찾지 못했어요");
  expect(un.findAll("ul")).toHaveLength(0);
  expect(un.findAll(".notice-detail").map((x) => x.text())).toEqual([
    "'없는곳' — 등록된 장소에서 찾지 못했어요", "'꼭 갈 곳' 줄에서 장소 이름으로 찾아 고를 수 있어요."]);
  const cl = w.get('[data-testid="mv-closed"]');
  expect(cl.attributes("role")).toBe("status");
  expect(cl.get(".notice-title").text()).toBe("꼭 갈 곳이 휴무일이에요");
  const wdKo = "월화수목금토일"[wd - 1];
  expect(cl.findAll(".notice-detail").map((x) => x.text())).toEqual([
    `구로몬 시장 — ${m}/${d}(${wdKo}) 휴무`, "루트에는 그대로 넣었어요. 바꾸려면 카드의 [다른 곳으로 바꾸기]를 눌러 주세요."]);
  expect(cl.find("button").exists()).toBe(false); // 휴무 띠에는 할 일 버튼 없음
  await un.get('[data-testid="mv-unmatched-back"]').trigger("click"); // [조건 바꾸기] → 조건 화면
  expect(w.find('[data-testid="condition-form"]').exists()).toBe(true);
});

it("P4 결과: 휴무 요일이 여행 날짜와 다르면 '{요일}요일 휴무'", async () => {
  const other = (isoWeekday(defaultTripDate()) % 7) + 1;
  doneExtra = { must_visit_closed: [{ id: "pl_a", name_ko: "도톤보리", weekday: other }] };
  const w = await ready();
  await submitAndWait(w);
  expect(w.get('[data-testid="mv-closed"] .notice-detail').text()).toBe(`도톤보리 — ${"월화수목금토일"[other - 1]}요일 휴무`);
});

it("P4 결과: 못 찾음·휴무가 여럿이면 목록(못 찾음은 3줄 + '외 M곳'), 안내 띠 5종은 정해진 순서", async () => {
  const wd = isoWeekday(defaultTripDate());
  doneExtra = {
    fallback: true, note_unused: true, relaxed: ["radius"],
    must_visit_unmatched: ["가", "나", "다", "라", "마"],
    must_visit_closed: [{ id: "pl_a", name_ko: "도톤보리", weekday: wd }, { id: "pl_b", name_ko: "구로몬 시장", weekday: 1 }],
  };
  const w = await ready();
  await submitAndWait(w);
  expect(notices(w)).toEqual(["fallback", "mv-unmatched", "mv-closed", "note-unused", "relaxed"]);
  const un = w.get('[data-testid="mv-unmatched"]');
  expect(un.get(".notice-title").text()).toBe("꼭 갈 곳 5곳을 찾지 못했어요");
  expect(un.findAll("li").map((x) => x.text())).toEqual([
    "'가' — 등록된 장소에서 찾지 못했어요", "'나' — 등록된 장소에서 찾지 못했어요", "'다' — 등록된 장소에서 찾지 못했어요", "외 2곳"]);
  const cl = w.get('[data-testid="mv-closed"]');
  expect(cl.get(".notice-title").text()).toBe("꼭 갈 곳 2곳이 휴무일이에요");
  expect(cl.findAll("li")).toHaveLength(2);
  expect(w.findAll(".panel-scroll > .notice").every((n) => n.attributes("role") === "status" && n.get(".notice-head").text() === "안내")).toBe(true);
});

it("P4 결과: 휴무인 꼭 갈 곳을 [다른 곳으로 바꾸기]로 바꾸면 그 줄이 띠에서 지워지고, 마지막 줄이면 띠가 사라진다", async () => {
  doneExtra = { must_visit_closed: [{ id: "pl_b", name_ko: "구로몬 시장", weekday: 1 }, { id: "pl_a", name_ko: "도톤보리", weekday: 1 }] };
  stubFetch({ replace: () => new Response(JSON.stringify(REPLACED), { status: 200 }) });
  const w = await ready();
  await submitAndWait(w);
  expect(w.findAll('[data-testid="mv-closed"] li')).toHaveLength(2);
  await w.findAll('[data-testid="replace"]')[1].trigger("click"); // pl_b(2번)
  await w.get('[data-testid="replace-dislike"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="replace-status"]').text()).toContain("신세카이"));
  expect(w.get('[data-testid="mv-closed"]').text()).toContain("도톤보리");
  expect(w.get('[data-testid="mv-closed"]').text()).not.toContain("구로몬 시장");
  expect(w.find('[data-testid="mv-closed"] ul').exists()).toBe(false); // 한 곳 남아 문단 한 줄로
  expect(w.get('[data-testid="mv-closed"] .notice-title').text()).toBe("꼭 갈 곳이 휴무일이에요");
  expect(w.find('[data-testid="start-row"]').exists()).toBe(true); // 바꾸기 응답에 start가 없어도 출발점 유지
});

it("P4 결과: 안내가 없으면 꼭 갈 곳 띠도 없다", async () => {
  const w = await ready();
  await submitAndWait(w);
  expect(w.find('[data-testid="mv-unmatched"]').exists()).toBe(false);
  expect(w.find('[data-testid="mv-closed"]').exists()).toBe(false);
});

it("문서 팝업: 새 판으로 바꿔 보고 닫았다가 다시 열면 지금 유효한 판으로 돌아온다(개정 고지 기간)", async () => {
  vi.setSystemTime(new Date("2026-12-10T10:00:00+09:00"));
  const w = await ready();
  await submitAndWait(w);
  const link = w.get('[data-testid="result-footer"] [data-testid="terms-link"]');
  await link.trigger("click");
  const dlg = w.get('[data-testid="doc-dialog"]');
  await dlg.get('[data-testid="legal-to-new"]').trigger("click");
  expect(dlg.find('[data-testid="legal-to-current"]').exists()).toBe(true);
  await dlg.get('[data-testid="doc-close"]').trigger("click");
  await link.trigger("click");
  await flushPromises();
  expect(dlg.find('[data-testid="legal-to-new"]').exists()).toBe(true); // 다시 12월 9일판 + [바뀐 약관 보기]
  vi.useRealTimers();
});
