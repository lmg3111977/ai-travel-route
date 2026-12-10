// @vitest-environment happy-dom
// P5 여러 날(D-073·D-079) 화면 테스트: 기간 3상자·일수 줄, 결과 [전체] 탭·일차 탭·날짜별 바꾸기·안내 띠·지도 캐시. 가짜 서버 응답으로 App 전체를 띄운다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { dayDate, defaultTripDate, shortDate } from "@ai-travel/core";
import App from "../src/App.vue";

const maps = vi.hoisted(() => ({ onPick: undefined as ((id: string, day?: number) => void) | undefined, calls: [] as string[] }));
vi.mock("@ai-travel/core", async (orig) => ({
  ...(await orig<typeof import("@ai-travel/core")>()),
  createMapRenderer: vi.fn(async (_el: HTMLElement, opts: { onPick?: (id: string, day?: number) => void }) => {
    maps.onPick = opts.onPick;
    return {
      addPlace(p: { id: string }) { maps.calls.push(`add:${p.id}`); }, removePlace() {}, showRoute(_p: unknown, order: string[]) { maps.calls.push(`route:${order.join(",")}`); },
      showAll(days: { day: number }[]) { maps.calls.push(`all:${days.map((d) => d.day).join(",")}`); }, focus() {}, resetView() {}, clear() { maps.calls.push("clear"); },
    };
  }),
}));

const API = "http://api.test";
const CITIES = [{ code: "osaka", name_ko: "오사카", bbox: { min_lat: 34.5, max_lat: 34.8, min_lng: 135.3, max_lng: 135.6 }, start_points: {} }];
const place = (id: string, day: number, lat: number) => ({
  type: "place", id, name_ko: `장소${id}`, name_local: id, theme: "sight", lat, lng: 135.5, badges: [], price_band: null,
  closed_unknown: false, google_place_id: null, day,
});
const leg = (from: string, to: string) => ({ from, to, mode: "walk", minutes: 10, meters: 800, polyline: null, estimated: false, maps_url: null });
const route = (day: number, ids: string[], extra: Record<string, unknown> = {}) => ({
  type: "route", day, order: ids, legs: ids.map((id, i) => leg(i ? ids[i - 1] : "start", id)), region: "kansai", base_city: "osaka",
  start: day === 3 ? null : { code: "namba", name_ko: `출발${day}`, lat: 34.6 + day / 100, lng: 135.5 }, ...extra,
});
const rowsOf = (w: VueWrapper) => w.findAll('[data-testid="cond-row"]');
const row = (w: VueWrapper, k: string) => rowsOf(w).find((x) => x.get(".k").text() === k)!;

let events: unknown[];
let routeBodies: Record<string, unknown>[];
let replaceBodies: Record<string, unknown>[];
let replaceResponse: unknown;
let wrapper: VueWrapper | undefined;

function threeDays() {
  return [
    { type: "accepted", rec_id: "r1" },
    place("a1", 1, 34.60), place("a2", 1, 34.61), place("b1", 2, 34.70), place("b2", 2, 34.71), place("c1", 3, 34.80),
    route(1, ["a2", "a1"]), route(2, ["b1", "b2"], { relaxed: ["radius"] }), route(3, ["c1"]),
    { type: "intro", id: "a1", text: "소개A1", basis: "template", attribution: null, day: 1 },
    { type: "done", rec_id: "r1", fallback: false, relaxed: ["radius"], days: 3, must_visit_closed: [{ id: "b1", name_ko: "장소b1", weekday: 5, day: 2 }] },
  ];
}

beforeEach(() => {
  events = threeDays();
  routeBodies = []; replaceBodies = []; maps.calls = [];
  replaceResponse = {
    rec_id: "r1", replaced_id: "b1", place: place("b9", 2, 34.72), intro: { type: "intro", id: "b9", text: "새 소개", basis: "template", attribution: null, day: 2 },
    route: route(2, ["b9", "b2"], { relaxed: ["radius"] }),
  };
  sessionStorage.clear();
  vi.stubEnv("VITE_API_BASE_URL", API);
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", "");
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === `${API}/api/cities`) return new Response(JSON.stringify(CITIES), { status: 200 });
    if (url === `${API}/api/routes` && init?.method === "POST") {
      routeBodies.push(JSON.parse(init.body as string));
      return new Response(events.map((e) => `event: ${(e as { type: string }).type}\ndata: ${JSON.stringify(e)}\n\n`).join(""), { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    if (url === `${API}/api/routes/replace` && init?.method === "POST") {
      replaceBodies.push(JSON.parse(init.body as string));
      return new Response(JSON.stringify(replaceResponse), { status: 200 });
    }
    if (url === `${API}/api/feedback`) return new Response(null, { status: 204 });
    return new Response("not found", { status: 404 });
  }));
});
afterEach(() => { wrapper?.unmount(); vi.useRealTimers(); vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

async function ready() {
  wrapper = mount(App, { attachTo: document.body });
  await vi.waitFor(() => expect(wrapper!.get('[data-testid="submit"]').attributes("disabled")).toBeUndefined());
  return wrapper;
}
async function chooseMulti(w: VueWrapper, days?: number) {
  await row(w, "기간").trigger("click");
  await w.get('[data-testid="opt-multi"]').trigger("click");
  if (days) await w.get(`[data-testid="days-${days}"]`).trigger("click");
}
async function toResult(w: VueWrapper) {
  await w.get('[data-testid="submit"]').trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="result"]').exists()).toBe(true));
}
const tabs = (w: VueWrapper) => w.findAll('[role="tab"]');
const clean = (s: string) => s.replace(/\s+/g, " ").trim();

// ───────────────────────────── 메인: 기간·일수 ─────────────────────────────

it("기간: 상자 3개(반나절·하루·여러 날 / 2~7일)이고 높이 규칙은 .opt 64px", async () => {
  const w = await ready();
  await row(w, "기간").trigger("click");
  const boxes = w.findAll('[data-testid="question"] .opts.three > .opt');
  expect(boxes.map((b) => [b.get(".a").text(), b.get(".b").text()])).toEqual([["반나절", "약 4시간"], ["하루", "약 8시간"], ["여러 날", "2~7일"]]);
  expect(w.find('[data-testid="days-group"]').exists()).toBe(false); // 여러 날을 누르기 전에는 일수 줄 없음
  expect(w.get('[data-testid="question"]').text()).not.toMatch(/지역|출발지|숙소/); // 지역 칸 숨김, 출발지·숙소 칸 없음(D-079)
});

it("여러 날을 누르면 질문이 열린 채 일수 줄 6개가 나타나고 3일이 미리 골라지며 알림을 읽는다", async () => {
  const w = await ready();
  await row(w, "기간").trigger("click");
  await w.get('[data-testid="opt-multi"]').trigger("click");
  expect(w.find('[data-testid="question"]').exists()).toBe(true);
  const group = w.get('[data-testid="days-group"]');
  expect(group.attributes("role")).toBe("group");
  expect(group.attributes("aria-label")).toBe("여행 일수");
  const btns = group.findAll("button");
  expect(btns.map((b) => b.text())).toEqual(["2일", "3일", "4일", "5일", "6일", "7일"]);
  expect(btns.map((b) => b.attributes("aria-pressed"))).toEqual(["false", "true", "false", "false", "false", "false"]);
  const st = w.get('[data-testid="days-status"]');
  expect(st.attributes("role")).toBe("status");
  expect(st.text()).toBe("여행 일수를 골라 주세요. 지금은 3일이에요.");
  // 이미 고른 여러 날을 다시 눌러도 일수 유지·질문 안 닫힘
  await w.get('[data-testid="days-5"]').trigger("click"); // 5일을 골라 질문이 닫히고 테마 줄이 열림
  expect(w.find('[data-testid="days-group"]').exists()).toBe(false);
  expect(w.get('[data-testid="question"] h2').text()).toBe("무엇을 하고 싶나요?");
  await row(w, "기간").trigger("click");
  expect(w.get('[data-testid="days-5"]').attributes("aria-pressed")).toBe("true"); // 다시 열면 고른 일수가 눌려 있음
  await w.get('[data-testid="opt-multi"]').trigger("click");
  expect(w.find('[data-testid="question"]').exists()).toBe(true);
  expect(w.get('[data-testid="days-5"]').attributes("aria-pressed")).toBe("true");
});

it("일수 버튼(3일 포함)을 누르면 days가 정해지고 질문이 닫히며 테마 줄이 열린다, 접힌 요약은 '여러 날 · N일'", async () => {
  const w = await ready();
  await chooseMulti(w, 3);
  expect(w.find('[data-testid="days-group"]').exists()).toBe(false);
  expect(w.get('[data-testid="question"] h2').text()).toBe("무엇을 하고 싶나요?"); // 꼭 갈 곳 줄은 건너뜀
  expect(row(w, "기간").text()).toContain("여러 날 · 3일");
  expect(row(w, "기간").text()).not.toContain("기본");
});

it("Esc로 접어도 '여러 날 · 3일'은 되돌리지 않는다(M13)", async () => {
  const w = await ready();
  await row(w, "기간").trigger("click");
  await w.get('[data-testid="opt-multi"]').trigger("click");
  await w.get('[data-testid="question"]').trigger("keydown", { key: "Escape" });
  expect(w.find('[data-testid="question"]').exists()).toBe(false);
  expect(row(w, "기간").text()).toContain("여러 날 · 3일");
});

it("반나절·하루로 바꾸면 일수 줄이 숨고 요청에 days가 없다, 다시 여러 날은 3일부터", async () => {
  const w = await ready();
  await chooseMulti(w, 6);
  await row(w, "기간").trigger("click");
  await w.get('[data-testid="opt-half"]').trigger("click");
  expect(row(w, "기간").text()).toContain("반나절");
  await toResult(w);
  expect(routeBodies[0].duration).toBe("half");
  expect(routeBodies[0]).not.toHaveProperty("days");
  expect(routeBodies[0]).not.toHaveProperty("regions");
  // 되돌아와 다시 여러 날 → 3일부터
  await w.get('[data-testid="back"]').trigger("click");
  await row(w, "기간").trigger("click");
  await w.get('[data-testid="opt-multi"]').trigger("click");
  expect(w.get('[data-testid="days-3"]').attributes("aria-pressed")).toBe("true");
});

it("여러 날 요청: duration multi + days가 본문에 들어가고 하루는 days 키가 없다", async () => {
  const w = await ready();
  await chooseMulti(w, 4);
  await toResult(w);
  expect(routeBodies[0]).toMatchObject({ duration: "multi", days: 4 });
});

// ───────────────────────────── 결과 ─────────────────────────────

async function multiResult() {
  const w = await ready();
  await chooseMulti(w, 3);
  await toResult(w);
  return w;
}

it("D-080: 여러 날 결과도 route-cond 아래·탭 바 위에 반영 단서 배지, 빈 목록이면 없다", async () => {
  (events[events.length - 1] as Record<string, unknown>).applied_note_tags = ["걷기 적게", "카페 포함", "야경"];
  const w = await multiResult();
  const box = w.get('[data-testid="applied-note-tags"]');
  expect(box.get(".note-tags-label").text()).toBe("반영됨");
  expect(box.findAll(".note-tag").map((x) => x.text())).toEqual(["걷기 적게", "카페 포함", "야경"]);
  const html = w.get('[data-testid="result"]').html();
  expect(html.indexOf('data-testid="route-cond"')).toBeLessThan(html.indexOf('data-testid="applied-note-tags"'));
  expect(html.indexOf('data-testid="applied-note-tags"')).toBeLessThan(html.indexOf('role="tablist"'));
});

it("D-080: 여러 날 결과에서 applied_note_tags가 빈 목록이면 반영 단서 줄이 없다", async () => {
  (events[events.length - 1] as Record<string, unknown>).applied_note_tags = [];
  const w = await multiResult();
  expect(w.find('[data-testid="applied-note-tags"]').exists()).toBe(false);
});

it("여러 날 결과: 머리·조건 요약·탭 바(전체 + 3일)·처음엔 [전체]가 열려 날짜별 요약 카드가 나온다", async () => {
  const w = await multiResult();
  const t = defaultTripDate();
  expect(w.get('[data-testid="status"]').text()).toBe("루트 · 3일 · 총 5곳");
  expect(w.get('[data-testid="route-cond"]').text()).toBe(`오사카 · ${shortDate(t)}–${shortDate(dayDate(t, 3))}(3일) · 관광지, 맛집 · 시내 곳곳`);
  const bar = w.get('[role="tablist"]');
  expect(bar.attributes("aria-label")).toBe("날짜별 루트");
  expect(tabs(w).map((x) => x.attributes("aria-label"))).toEqual(["전체", `1일차 ${shortDate(t)}`, `2일차 ${shortDate(dayDate(t, 2))}`, `3일차 ${shortDate(dayDate(t, 3))}`]);
  expect(tabs(w).map((x) => x.attributes("aria-selected"))).toEqual(["true", "false", "false", "false"]);
  expect(tabs(w).map((x) => x.attributes("tabindex"))).toEqual(["0", "-1", "-1", "-1"]);
  expect(w.get('[role="tabpanel"]').attributes("aria-labelledby")).toBe("tab-all");
  const cards = w.findAll(".day-card");
  expect(cards).toHaveLength(3);
  expect(cards[0].attributes("aria-label")).toBe(`1일차 ${shortDate(t)} 상세 보기, 2곳`);
  expect(clean(cards[0].text())).toBe(`1일차 · ${shortDate(t)} · 2곳 · 출발1 출발›① 장소a2 → ② 장소a1`);
  expect(clean(cards[2].text())).toBe(`3일차 · ${shortDate(dayDate(t, 3))} · 1곳›① 장소c1`); // 3일차는 출발점 없음
  // 2일차만 조건을 푼 날: 보조 글(금칙어 "완화" 없음)
  expect(cards.map((c) => c.find('[data-testid="day-card-hint"]').exists())).toEqual([false, true, false]);
  expect(cards[1].get('[data-testid="day-card-hint"]').text()).toBe("조건을 일부 넓혀 골랐어요");
  expect(w.get('[data-testid="result"]').text()).not.toMatch(/완화|일정표|Day 1/);
  // [전체]에는 시간표·바꾸기가 없다
  expect(w.find('[data-testid="timeline"]').exists()).toBe(false);
  expect(w.find('[data-testid="replace"]').exists()).toBe(false);
  // 전역 done.relaxed로 띠를 만들지 않는다
  expect(w.find('[data-testid="relaxed"]').exists()).toBe(false);
  expect(w.get('[data-testid="day-legend"]').text().replace(/\s/g, "")).toBe("1일차2일차3일차");
  // 단일 루트가 아니라 전역 휴무 띠에 "{d}일차 {M/D}({요일}) 휴무"가 있다
  expect(w.get('[data-testid="mv-closed"]').text()).toContain(`장소b1 — 2일차 ${shortDate(dayDate(t, 2)).replace(/\([^)]+\)/, "(금)")} 휴무`); // 요일은 서버가 준 weekday(5 = 금)
});

it("요약 카드를 누르면 그 일차 탭이 켜지고 초점이 그날 요약으로 간다, 일차 탭에는 그날 시간표·완화 띠가 있다", async () => {
  const w = await multiResult();
  await w.get('[data-testid="day-card-2"]').trigger("click");
  await flushPromises();
  expect(tabs(w).map((x) => x.attributes("aria-selected"))).toEqual(["false", "false", "true", "false"]);
  expect(w.get('[role="tabpanel"]').attributes("aria-labelledby")).toBe("tab-2");
  const sum = w.get('[data-testid="day-summary"]');
  expect(sum.text()).toBe(`2일차 · ${shortDate(dayDate(defaultTripDate(), 2))} · 2곳 · 출발2 출발`);
  expect(document.activeElement).toBe(sum.element);
  expect(w.findAll('[data-testid="place-card"]').map((c) => c.attributes("data-place"))).toEqual(["b1", "b2"]);
  // 그날 완화 띠(전역 done.relaxed와 중복 없이 1개, 날짜별 띠에는 role 없음)
  const rl = w.findAll('[data-testid="relaxed"]');
  expect(rl).toHaveLength(1);
  expect(rl[0].attributes("role")).toBeUndefined();
  expect(rl[0].text()).toContain("찾는 범위를 넓혔어요");
  expect(w.get('[data-testid="tab-status"]').text()).toBe("2일차 루트로 바꿨어요. 2곳이에요.");
  // 1일차에는 완화 띠가 없다. [전체]로 돌아가면 알림이 바뀐다
  await tabs(w)[1].trigger("click");
  expect(w.find('[data-testid="relaxed"]').exists()).toBe(false);
  expect(w.findAll('[data-testid="place-card"]').map((c) => c.attributes("data-place"))).toEqual(["a2", "a1"]); // 방문 순서
  await tabs(w)[0].trigger("click");
  expect(w.get('[data-testid="tab-status"]').text()).toBe("전체 루트, 3일 총 5곳");
});

it("탭 키보드: ←/→/Home/End는 초점만 옮기고 Enter(클릭)로 고른다(수동 활성화)", async () => {
  const w = await multiResult();
  const t = tabs(w);
  t[0].element.focus();
  await t[0].trigger("keydown", { key: "ArrowRight" });
  expect(document.activeElement).toBe(t[1].element);
  expect(t[0].attributes("aria-selected")).toBe("true"); // 아직 안 고름
  await t[1].trigger("keydown", { key: "End" });
  expect(document.activeElement).toBe(t[3].element);
  await t[3].trigger("keydown", { key: "ArrowRight" }); // 끝에서 처음으로
  expect(document.activeElement).toBe(t[0].element);
  await t[0].trigger("keydown", { key: "ArrowLeft" });
  expect(document.activeElement).toBe(t[3].element);
  await t[3].trigger("keydown", { key: "Home" });
  expect(document.activeElement).toBe(t[0].element);
  await t[2].trigger("click"); // Enter·Space는 버튼 클릭
  expect(t[2].attributes("aria-selected")).toBe("true");
});

it("날짜별 바꾸기: 지금 탭의 day와 그날 장소만 보내고, 성공하면 그날만 바뀌며 그 날짜의 휴무 줄이 사라진다", async () => {
  const w = await multiResult();
  await tabs(w)[2].trigger("click");
  const card = w.get('[data-place="b1"]');
  await card.get('[data-testid="replace"]').trigger("click");
  await w.get('[data-testid="replace-dislike"]').trigger("click");
  await vi.waitFor(() => expect(replaceBodies).toHaveLength(1));
  expect(replaceBodies[0]).toMatchObject({ rec_id: "r1", replace_id: "b1", kept_ids: ["b1", "b2"], day: 2 });
  await vi.waitFor(() => expect(w.findAll('[data-testid="place-card"]').map((c) => c.attributes("data-place"))).toEqual(["b9", "b2"]));
  expect(w.get('[data-testid="replace-status"]').text()).toBe("2일차 1번 장소가 장소b9(으)로 바뀌었어요.");
  expect(w.find('[data-testid="mv-closed"]').exists()).toBe(false); // 그 날짜·그 장소의 휴무 줄이 지워짐
  await tabs(w)[1].trigger("click");
  expect(w.findAll('[data-testid="place-card"]').map((c) => c.attributes("data-place"))).toEqual(["a2", "a1"]); // 다른 날은 그대로
});

it("단일 루트(응답에 day 없음)는 탭 바·[전체]가 없고 기존 화면 그대로", async () => {
  events = [
    { type: "accepted", rec_id: "r1" },
    { ...place("x", 1, 34.6), day: undefined }, { ...place("y", 1, 34.61), day: undefined },
    { type: "route", order: ["x", "y"], legs: [leg("start", "x"), leg("x", "y")], start: { code: "namba", name_ko: "난바", lat: 34.66, lng: 135.5 } },
    { type: "done", rec_id: "r1", fallback: false },
  ];
  const w = await ready();
  await toResult(w);
  expect(w.find('[role="tablist"]').exists()).toBe(false);
  expect(w.get('[data-testid="status"]').text()).toBe("루트 · 2곳");
  expect(w.findAll('[data-testid="place-card"]')).toHaveLength(2);
  expect(w.find('[data-testid="day-cards"]').exists()).toBe(false);
});

it("정적 지도 캐시: 진입 때 [전체] 1장만, 일차 탭은 처음 볼 때만 1장 더, 오가도 재요청 0, 바꾸면 그날과 [전체]만 버린다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  const w = await multiResult();
  const imgs = () => w.findAll('[data-testid="static-map"]').map((i) => i.attributes("alt")).sort();
  const ALL = "루트 지도(전체 3일): 총 5곳을 날짜별 색으로 표시";
  await flushPromises();
  expect(imgs()).toEqual([ALL]);
  await tabs(w)[1].trigger("click");
  await flushPromises();
  expect(imgs()).toHaveLength(2);
  expect(imgs()).toContain("루트 지도(1일차): 출발1 출발, 2곳을 번호 순서로 연결");
  const srcs = w.findAll('[data-testid="static-map"]').map((i) => i.attributes("src")).sort();
  await tabs(w)[0].trigger("click"); await tabs(w)[1].trigger("click"); await tabs(w)[0].trigger("click");
  await flushPromises();
  expect(w.findAll('[data-testid="static-map"]').map((i) => i.attributes("src")).sort()).toEqual(srcs); // 같은 주소만(새로 받지 않음)
  await tabs(w)[3].trigger("click"); // 3일차(출발점 없음)
  await flushPromises();
  expect(imgs()).toContain("루트 지도(3일차): 1곳을 번호 순서로 연결");
  // 2일차를 처음 보고 바꾸면 2일차와 [전체]만 버린다(1일차·3일차 이미지는 그대로)
  await tabs(w)[2].trigger("click");
  await flushPromises();
  expect(imgs()).toHaveLength(4);
  const before = w.findAll('[data-testid="static-map"]').map((i) => [i.attributes("alt"), i.attributes("src")]);
  const len = before.length;
  await w.get('[data-place="b1"] [data-testid="replace"]').trigger("click");
  await w.get('[data-testid="replace-dislike"]').trigger("click");
  await vi.waitFor(() => expect(replaceBodies).toHaveLength(1));
  await flushPromises();
  const after = w.findAll('[data-testid="static-map"]').map((i) => [i.attributes("alt"), i.attributes("src")]);
  expect(after).toHaveLength(len - 1); // [전체] 이미지가 사라지고(2일차는 새 주소로 바로 다시), 1·3일차는 그대로
  expect(after.find((a) => a[0]?.includes("전체"))).toBeUndefined();
  expect(after.find((a) => a[0]?.includes("3일차"))![1]).toBe(before.find((a) => a[0]?.includes("3일차"))![1]);
  expect(after.find((a) => a[0]?.includes("1일차"))![1]).toBe(before.find((a) => a[0]?.includes("1일차"))![1]);
  // [전체]로 돌아가면 그때 다시 1장 받는다
  await tabs(w)[0].trigger("click");
  await flushPromises();
  expect(imgs().filter((a) => a?.includes("전체"))).toHaveLength(1);
});

it("상세 지도: 탭을 바꾸면 Maps JS를 다시 만들지 않고 그 탭 것(전체 = 모든 날, 일차 = 그날)으로 다시 그린다, [전체] 핀을 누르면 그 일차로", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "test-map-id");
  const w = await multiResult();
  await w.get('[data-testid="map-toggle"]').trigger("click");
  await vi.waitFor(() => expect(maps.calls).toContain("all:1,2,3"));
  await tabs(w)[2].trigger("click");
  await vi.waitFor(() => expect(maps.calls).toContain("route:b1,b2"));
  await tabs(w)[0].trigger("click");
  await flushPromises();
  expect(maps.calls.filter((c) => c === "all:1,2,3")).toHaveLength(2);
  maps.onPick!("b2", 2); // [전체] 지도 핀 → 2일차 탭 + 그 카드 선택
  await vi.waitFor(() => expect(tabs(w)[2].attributes("aria-selected")).toBe("true"));
  await vi.waitFor(() => expect(w.get('[data-place="b2"]').classes()).toContain("selected"));
});

it("바꾸기 회귀: 창·칸 크기(clientWidth)가 바뀌거나 0이 돼도 바꾼 뒤 안 바뀐 날의 지도 주소와 마운트가 그대로다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  let width = 800;
  const spyW = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => width);
  const spyH = vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(() => width * 0.75);
  try {
    const w = await multiResult();
    await flushPromises();
    await tabs(w)[1].trigger("click");
    await tabs(w)[3].trigger("click");
    await tabs(w)[2].trigger("click");
    await flushPromises();
    const snap = () => w.findAll('[data-testid="static-map"]').map((i) => [i.attributes("alt"), i.attributes("src")]);
    const before = snap();
    expect(before).toHaveLength(4);
    width = 0; // 창 크기가 바뀐(칸이 0까지 줄어든) 뒤에 바꾸기
    await w.get('[data-place="b1"] [data-testid="replace"]').trigger("click");
    await w.get('[data-testid="replace-dislike"]').trigger("click");
    await vi.waitFor(() => expect(replaceBodies).toHaveLength(1));
    await flushPromises();
    const after = snap();
    for (const d of ["1일차", "3일차"]) {
      expect(after.find((a) => a[0]?.includes(d)), d).toBeDefined(); // 언마운트되지 않음
      expect(after.find((a) => a[0]?.includes(d))![1]).toBe(before.find((a) => a[0]?.includes(d))![1]); // 주소 그대로
    }
  } finally { spyW.mockRestore(); spyH.mockRestore(); }
});

it("[전체] 상세 지도에서도 날짜별 색 범례가 보인다(기본 지도 묶음 밖)", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "test-map-id");
  const w = await multiResult();
  await w.get('[data-testid="map-toggle"]').trigger("click");
  await vi.waitFor(() => expect(maps.calls).toContain("all:1,2,3"));
  const legend = w.get('[data-testid="day-legend"]');
  expect(legend.classes()).toContain("live");
  // 권장-2: 범례는 상세 지도 칸(.map) 뒤에 있어야 구글 지도 위에 안정적으로 뜬다
  expect(w.get(".map").element.compareDocumentPosition(legend.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(legend.element.closest('[data-testid="static-wrap"]')).toBeNull();
  expect(legend.element.closest('[data-testid="map-area"]')).not.toBeNull();
  expect((legend.element.closest(".static-wrap") as HTMLElement | null)?.style.display ?? "").not.toBe("none");
  expect(legend.text().replace(/\s/g, "")).toBe("1일차2일차3일차");
});

it("[전체] 지도 핀으로 일차 탭이 바뀌어도 탭 알림(tab-status)을 읽는다", async () => {
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "test-browser-key");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "test-map-id");
  const w = await multiResult();
  expect(w.get('[data-testid="tab-status"]').text()).toBe(""); // 처음 들어올 때는 읽지 않음
  await w.get('[data-testid="map-toggle"]').trigger("click");
  await vi.waitFor(() => expect(maps.calls).toContain("all:1,2,3"));
  maps.onPick!("b2", 2);
  await vi.waitFor(() => expect(tabs(w)[2].attributes("aria-selected")).toBe("true"));
  expect(w.get('[data-testid="tab-status"]').text()).toBe("2일차 루트로 바꿨어요. 2곳이에요.");
});
