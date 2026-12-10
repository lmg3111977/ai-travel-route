// @vitest-environment happy-dom
// 대중교통 [추정] 구간 보정(D-074·D-082·3-UI-A, 결과.md 5-1) 화면 테스트: 배너·비모달 패널·붙여넣기 → 미리보기 → 확정(M8 칩)·접힘(M9)·터치 안내·바꾸기 유지·별점 지연.
// 붙여넣기 글은 형식만 흉내 낸 가짜 글이다(D-025). 가짜 서버 응답으로 App 전체를 띄운다.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { FEEDBACK_PROMPT_DELAY_MS } from "@ai-travel/core";
import App from "../src/App.vue";

vi.mock("@ai-travel/core", async (orig) => ({
  ...(await orig<typeof import("@ai-travel/core")>()),
  createMapRenderer: vi.fn(async () => ({ addPlace() {}, removePlace() {}, showAll() {}, showRoute() {}, focus() {}, resetView() {}, clear() {} })),
}));

const API = "http://api.test";
const CITIES = [{ code: "osaka", name_ko: "오사카", bbox: { min_lat: 34.5, max_lat: 34.8, min_lng: 135.3, max_lng: 135.6 }, start_points: {} }];
const place = (id: string, extra: Record<string, unknown> = {}) => ({
  type: "place", id, name_ko: `장소${id}`, name_local: `場所${id}`, theme: "sight", lat: 34.67, lng: 135.5, badges: [], price_band: null, closed_unknown: false, google_place_id: `gp_${id}`, ...extra,
});
const walk = (from: string, to: string) => ({ from, to, mode: "walk", minutes: 5, meters: 300, polyline: null, estimated: false, maps_url: null });
const transit = (from: string, to: string) => ({ from, to, mode: "transit_est", minutes: 15, meters: 3000, polyline: null, estimated: true, maps_url: "https://maps.test/t" });
const START = { code: "namba", name_ko: "난바", lat: 34.6662, lng: 135.5013 };

const singleEvents = (rec = "r1") => [
  { type: "accepted", rec_id: rec }, place("a"), place("b"), place("c"),
  { type: "route", order: ["a", "b", "c"], legs: [walk("start", "a"), transit("a", "b"), transit("b", "c")], start: START },
  { type: "done", rec_id: rec, fallback: false },
];
const multiEvents = () => [
  { type: "accepted", rec_id: "m1" }, place("a", { day: 1 }), place("b", { day: 1 }), place("c", { day: 2 }), place("d", { day: 2 }),
  { type: "route", day: 1, order: ["a", "b"], legs: [transit("a", "b")], start: START },
  { type: "route", day: 2, order: ["c", "d"], legs: [transit("c", "d")], start: START },
  { type: "done", rec_id: "m1", fallback: false, days: 2 },
];

// 형식만 흉내 낸 가짜 글(결과.md 5-1-11 예 1·예 5 모양)
const I = "\uE000";
const TEXT_TRANSIT = ["저장됨", "SECRETMEMO 내 최근 항목", "오후 3:05 - 오후 3:44(39분)", "¥420 39분", "출발: 가나역 〒000-0001 가상현", "도착: 마바공원", I,
  "오후 3:08", "가나역", "승강장 3", "가상선 쾌속", "12분", "(정류장/역 4개)", "오후 3:20", "다라역", "승강장 2", "도보", "약 4분, 250 m",
  "오후 3:24", "다라남역", "샘플선 보통", "15분", "(정류장/역 6개)", "오후 3:41", "마바역", "요금: AB¥420", "가상데이터 - 대중교통 데이터 생산자"].join("\n");
const TEXT_WALK = ["출발: 가나역", "도착: 다라공원", "오후 2:00", "도보", "약 9분, 620 m"].join("\n");
const TEXT_DIRECT = ["오후 1:10 - 오후 1:31(21분)", "출발: 가나역", "도착: 다라역", "오후 1:13", "가나역", "샘플선", "18분", "(정류장/역 7개)", "오후 1:31", "다라역"].join("\n");

let events: unknown[];
let fetchCalls: string[];
let replaceResponse: unknown;
let wrapper: VueWrapper | undefined;
const realMatchMedia = window.matchMedia;

/** desktop = (pointer: fine) and (min-width: 641px) 일치 여부, reduce = prefers-reduced-motion */
function media(o: { desktop?: boolean; reduce?: boolean } = {}) {
  const { desktop = true, reduce = false } = o;
  window.matchMedia = ((q: string) => ({
    matches: q.includes("pointer: fine") ? desktop : q.includes("reduced-motion") ? reduce : false, media: q,
    addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false,
  })) as typeof window.matchMedia;
}

beforeEach(() => {
  events = singleEvents();
  fetchCalls = [];
  replaceResponse = {
    rec_id: "r1", replaced_id: "c", place: place("x"), intro: { type: "intro", id: "x", text: "새 소개", basis: "template", attribution: null },
    route: { type: "route", order: ["a", "b", "x"], legs: [walk("start", "a"), transit("a", "b"), transit("b", "x")], start: START },
  };
  sessionStorage.clear();
  media();
  vi.stubEnv("VITE_API_BASE_URL", API);
  vi.stubEnv("VITE_TURNSTILE_SITE_KEY", "");
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "");
  vi.stubEnv("VITE_GOOGLE_MAP_ID", "");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    fetchCalls.push(`${init?.method ?? "GET"} ${url}`);
    if (url === `${API}/api/cities`) return new Response(JSON.stringify(CITIES), { status: 200 });
    if (url === `${API}/api/routes` && init?.method === "POST") {
      return new Response(events.map((e) => `event: ${(e as { type: string }).type}\ndata: ${JSON.stringify(e)}\n\n`).join(""), { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    if (url === `${API}/api/routes/replace` && init?.method === "POST") return new Response(JSON.stringify(replaceResponse), { status: 200 });
    if (url === `${API}/api/feedback`) return new Response(null, { status: 204 });
    return new Response("not found", { status: 404 });
  }));
});
afterEach(() => {
  wrapper?.unmount();
  document.body.innerHTML = "";
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.matchMedia = realMatchMedia;
});

async function toResult() {
  wrapper = mount(App, { attachTo: document.body });
  await vi.waitFor(() => expect(wrapper!.get('[data-testid="submit"]').attributes("disabled")).toBeUndefined());
  await wrapper.get("form").trigger("submit");
  await vi.waitFor(() => expect(wrapper!.find('[data-testid="result"]').exists()).toBe(true));
  return wrapper;
}
const fixPanel = () => document.querySelector<HTMLElement>('[data-testid="fix-panel"]');
const sp = (t: string) => t.replace(/\s+/g, "");
const bannerText = (w: VueWrapper) => sp(w.find('[data-testid="fix-banner"]').text());
const legRow = (key: string) => document.querySelector<HTMLElement>(`[data-fix-key="${key}"]`)!;
/** 붙여넣기 이벤트(clipboardData)로 글을 넣는다 — 칸에는 글자가 남지 않는다 */
async function paste(w: VueWrapper, text: string) {
  const ta = w.get('[data-testid="fix-paste"]');
  const ev = new Event("paste", { bubbles: true, cancelable: true }) as Event & { clipboardData?: unknown };
  ev.clipboardData = { getData: () => text };
  ta.element.dispatchEvent(ev);
  await flushPromises();
  return ev;
}

it("데스크톱: 시간표 위에 한 줄 배너(닫기 없음, N 굵게) + [실제 정보로 보정하기], 구간 줄마다 [이 구간 보정하기]", async () => {
  const w = await toResult();
  const b = w.get('[data-testid="fix-banner"]');
  expect(sp(b.text())).toBe(sp("대중교통 2구간이 추정값이에요 실제 정보로 보정하기"));
  expect(b.get("b").text()).toBe("2");
  expect(b.attributes("role")).toBeUndefined(); // 평범한 영역
  expect(w.find('[data-testid="fix-banner-x"]').exists()).toBe(false); // 데스크톱 배너에는 닫기가 없다
  // 위치: 시간표(.tl) 앞
  expect(b.element.compareDocumentPosition(w.get('[data-testid="timeline"]').element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(w.findAll('[data-testid="fix-leg-btn"]').map((x) => x.text())).toEqual(["이 구간 보정하기", "이 구간 보정하기"]);
  expect(w.findAll('[data-testid="estimate-badge"]')).toHaveLength(2);
  expect(w.get('[data-testid="result"]').text()).not.toContain("전철");
});

it("추정 대중교통이 없는 루트(도보만)에는 배너가 없다", async () => {
  events = [{ type: "accepted", rec_id: "r1" }, place("a"), place("b"), { type: "route", order: ["a", "b"], legs: [walk("start", "a"), walk("a", "b")], start: START }, { type: "done", rec_id: "r1", fallback: false }];
  const w = await toResult();
  expect(w.find('[data-testid="fix-banner"]').exists()).toBe(false);
});

it("터치·모바일: 안내 문장 + [✕ 안내 닫기]만(보정 버튼·구간 줄 버튼 없음), 닫으면 접히고 같은 추천에서는 안 보이며 새 추천에서는 다시 보인다", async () => {
  media({ desktop: false });
  const w = await toResult();
  expect(bannerText(w)).toBe(sp("대중교통 2구간이 추정값이에요 · 컴퓨터에서 실제 정보로 보정할 수 있어요 ✕"));
  expect(w.find('[data-testid="fix-banner-btn"]').exists()).toBe(false);
  expect(w.find('[data-testid="fix-leg-btn"]').exists()).toBe(false);
  const x = w.get('[data-testid="fix-banner-x"]');
  expect(x.attributes("aria-label")).toBe("안내 닫기");
  vi.useFakeTimers();
  await x.trigger("click");
  expect(w.find('[data-testid="fix-banner-wrap"]').classes()).toContain("hiding"); // 3초 대기 없이 바로 접히기 시작(M9)
  await vi.advanceTimersByTimeAsync(240);
  expect(w.find('[data-testid="fix-banner"]').exists()).toBe(false);
  expect(JSON.stringify({ ...sessionStorage })).not.toContain("fix"); // 닫힘 상태는 화면 메모리만
  vi.useRealTimers();
  expect(w.find('[data-testid="fix-panel"]').exists()).toBe(false);
  // 새 추천이면 다시 보인다
  events = singleEvents("r2");
  await w.get('[data-testid="again"]').trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="fix-banner"]').exists()).toBe(true));
});

it("터치 배너를 닫으면 초점이 다음 눌릴 곳(시간표 첫 버튼)으로 간다", async () => {
  media({ desktop: false });
  const w = await toResult();
  (w.get('[data-testid="fix-banner-x"]').element as HTMLElement).focus();
  await w.get('[data-testid="fix-banner-x"]').trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="fix-banner"]').exists()).toBe(false));
  await vi.waitFor(() => expect(document.activeElement?.closest(".tl")).not.toBeNull());
});

it("matchMedia가 없는 환경은 보정 불가(터치 안내)로 안전하게 처리한다", async () => {
  (window as { matchMedia?: unknown }).matchMedia = undefined;
  const w = await toResult();
  expect(w.find('[data-testid="fix-banner-btn"]').exists()).toBe(false);
  expect(bannerText(w)).toContain(sp("컴퓨터에서 실제 정보로 보정할 수 있어요"));
});

it("배너 버튼 → 비모달 패널(complementary, dialog·aria-modal 없음), 초점은 제목, Esc·✕로 닫으면 연 버튼으로 초점 복귀, 바깥 클릭으로는 안 닫힘", async () => {
  const w = await toResult();
  const btn = w.get('[data-testid="fix-banner-btn"]');
  (btn.element as HTMLElement).focus();
  await btn.trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  const p = fixPanel()!;
  expect(p.getAttribute("role")).toBe("complementary");
  expect(p.getAttribute("aria-label")).toBe("대중교통 구간 보정");
  expect(p.getAttribute("aria-modal")).toBeNull();
  expect(document.querySelector("dialog[open], [role=dialog], [aria-modal]")).toBeNull();
  expect(document.activeElement).toBe(w.get('[data-testid="fix-title"]').element);
  expect(w.get('[data-testid="fix-leg"]').text()).toBe("장소a → 장소b");
  expect(w.get('[data-testid="fix-left"]').text()).toBe("남은 추정 구간 2곳");
  // 닫기 버튼은 ✕ 하나(이름 "보정 패널 닫기"), 별도 텍스트 [닫기] 없음
  expect(p.querySelectorAll('button[aria-label="보정 패널 닫기"]')).toHaveLength(1);
  expect([...p.querySelectorAll("button")].filter((b) => b.textContent?.trim() === "닫기")).toHaveLength(0);
  // 지도 링크: 새 탭, 키 없는 Maps URLs(transit·hl=ko), 일본어 이름 + place_id
  const a = w.get('[data-testid="fix-open-maps"]');
  expect(a.attributes("target")).toBe("_blank");
  expect(a.attributes("rel")).toBe("noopener noreferrer");
  const u = new URL(a.attributes("href")!);
  expect(Object.fromEntries(u.searchParams)).toMatchObject({ api: "1", origin: "場所a", origin_place_id: "gp_a", destination: "場所b", destination_place_id: "gp_b", travelmode: "transit", hl: "ko" });
  expect(u.searchParams.has("key")).toBe(false);
  // 바깥 클릭으로 닫히지 않고, 시간표·지도는 계속 눌린다
  await w.get('[data-testid="status"]').trigger("click");
  expect(fixPanel()).not.toBeNull();
  // Esc(패널 안 초점) → 닫힘 + 연 버튼으로 초점
  await w.get('[data-testid="fix-title"]').trigger("keydown", { key: "Escape" });
  await vi.waitFor(() => expect(fixPanel()).toBeNull());
  expect(document.activeElement).toBe(btn.element);
  // ✕로도 닫힌다
  await btn.trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  await w.get('[data-testid="fix-close"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).toBeNull());
});

it("구간 줄 [이 구간 보정하기]로 그 구간을 열고, 닫으면 그 링크로 초점이 돌아온다. [다음 구간]은 남은 구간을 돈다", async () => {
  const w = await toResult();
  const btns = w.findAll('[data-testid="fix-leg-btn"]');
  (btns[1].element as HTMLElement).focus();
  await btns[1].trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  expect(w.get('[data-testid="fix-leg"]').text()).toBe("장소b → 장소c");
  expect(w.get('[data-testid="status"]').exists()).toBe(true);
  await w.get('[data-testid="fix-next"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="fix-leg"]').text()).toBe("장소a → 장소b"));
  expect(document.activeElement).toBe(w.get('[data-testid="fix-title"]').element);
  await w.get('[data-testid="fix-prev"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="fix-leg"]').text()).toBe("장소b → 장소c"));
  await w.get('[data-testid="fix-close"]').trigger("click");
  await vi.waitFor(() => expect(document.activeElement).toBe(btns[1].element));
});

it("붙여넣으면 칸이 비고 원문은 저장소·fetch·콘솔 어디에도 안 남으며, 출발 앞 개인정보 줄은 화면에도 안 나온다", async () => {
  const log = vi.spyOn(console, "log"), err = vi.spyOn(console, "error"), warn = vi.spyOn(console, "warn"), info = vi.spyOn(console, "info");
  const w = await toResult();
  const calls = fetchCalls.length;
  const store = () => JSON.stringify([{ ...sessionStorage }, { ...localStorage }]);
  const before = store();
  await w.get('[data-testid="fix-banner-btn"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  const ev = await paste(w, TEXT_TRANSIT);
  expect(ev.defaultPrevented).toBe(true);
  expect(w.find('[data-testid="fix-paste"]').exists()).toBe(false); // 붙여넣기 칸은 미리보기로 바뀐다
  const body = fixPanel()!.textContent!;
  expect(body).toContain("총 39분 · 환승 1회");
  expect(body).toContain("모두 읽었어요");
  expect(body).toContain("가나역 · 3번 승강장");
  expect(body).toContain("가상선 쾌속 · 12분 · 정거장 4개");
  expect(body).toContain("요금 ¥420");
  expect(body).toContain("출처: 가상데이터 - 대중교통 데이터 생산자");
  expect(body).not.toContain("SECRETMEMO");
  expect(document.body.innerHTML).not.toContain("SECRETMEMO");
  expect(w.get('[data-testid="fix-status"]').text()).toBe("읽은 줄 7개, 읽지 못한 줄 0개예요.");
  expect(fetchCalls.length).toBe(calls); // 전송 0
  expect(JSON.stringify([sessionStorage, localStorage, { ...sessionStorage }, { ...localStorage }])).not.toContain("SECRETMEMO");
  expect(store()).toBe(before);
  for (const s of [log, err, warn, info]) expect(JSON.stringify(s.mock.calls)).not.toContain("SECRETMEMO");
  // [다시 붙여넣기]로 칸이 돌아오고 비어 있다
  await w.get('[data-testid="fix-repaste"]').trigger("click");
  expect((w.get('[data-testid="fix-paste"]').element as HTMLTextAreaElement).value).toBe("");
});

it("붙여넣기 이벤트 없이 칸에 들어온 글은 [읽기]를 눌러 읽고 칸을 비운다", async () => {
  const w = await toResult();
  await w.get('[data-testid="fix-banner-btn"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  expect(w.find('[data-testid="fix-read"]').exists()).toBe(false);
  const ta = w.get('[data-testid="fix-paste"]');
  await ta.setValue(TEXT_DIRECT);
  await w.get('[data-testid="fix-read"]').trigger("click");
  expect(fixPanel()!.textContent).toContain("총 21분 · 환승 없음");
});

it("해석 실패: 출발 줄이 없으면 안내 + [다시 붙여넣기]만, 칸은 비어 있다", async () => {
  const w = await toResult();
  await w.get('[data-testid="fix-banner-btn"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  await paste(w, "SECRETMEMO\n최근 항목\nPlatform 3");
  const f = w.get('[data-testid="fix-fail"]');
  expect(f.text()).toContain("이동 방법 글을 찾지 못했어요");
  expect(f.text()).not.toContain("SECRETMEMO");
  expect(w.find('[data-testid="fix-confirm"]').exists()).toBe(false);
  await w.get('[data-testid="fix-repaste"]').trigger("click");
  expect(w.find('[data-testid="fix-paste"]').exists()).toBe(true);
});

it("미리보기: 못 읽은 줄은 막지 않고(확정 가능) 빼기·고치기·검증 오류 글", async () => {
  const w = await toResult();
  await w.get('[data-testid="fix-banner-btn"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  await paste(w, ["출발: 가나역", "도착: 다라역", "오후 1:00", "가나역", "차내 와이파이", "샘플선", "10분", "(정류장/역 3개)", "오후 1:10", "다라역"].join("\n"));
  expect(w.get('[data-testid="fix-summary"]').text()).toBe("1줄을 읽지 못했어요");
  expect(w.get('[data-testid="fix-skip-note"]').text()).toBe("읽지 못한 줄 1개는 빼고 확정해요.");
  expect(w.get('[data-testid="fix-confirm"]').attributes("aria-disabled")).toBeUndefined();
  // 타는 시간 고치기: 잘못된 값은 오류 글, 맞는 값은 적용
  await w.get('[data-edit-btn$="-ride"]').trigger("click");
  const min = w.get('input[id^="fe-"][id$="-minutes"]');
  await min.setValue("0");
  await w.get('[data-testid="fix-apply"]').trigger("click");
  expect(w.get('[data-testid="fix-edit-error"]').text()).toBe("시간은 1~999 사이 숫자로 적어 주세요.");
  await min.setValue("12");
  await w.get('[data-testid="fix-apply"]').trigger("click");
  expect(w.get('[data-testid="fix-preview-head"]').text()).toContain("12분");
  // Esc는 줄 수정만 취소(패널은 그대로)
  await w.get('[data-edit-btn$="-ride"]').trigger("click");
  await w.get('input[id^="fe-"][id$="-minutes"]').trigger("keydown", { key: "Escape" });
  expect(w.find('[data-testid="fix-apply"]').exists()).toBe(false);
  expect(fixPanel()).not.toBeNull();
  await w.get('[data-testid="fix-drop"]').trigger("click");
  expect(w.get('[data-testid="fix-summary"]').text()).toBe("모두 읽었어요");
});

it("확정(움직임 줄이기): 칩 DOM 없이 즉시 값·[보정함]으로 바뀌고 알림·배너 수가 줄며 다음 구간으로 간다", async () => {
  media({ reduce: true });
  const w = await toResult();
  await w.get('[data-testid="fix-banner-btn"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  await paste(w, TEXT_TRANSIT);
  await w.get('[data-testid="fix-confirm"]').trigger("click");
  expect(document.querySelector('[data-testid="fly-chip"]')).toBeNull(); // 칩 DOM을 아예 만들지 않는다
  const row = legRow("0|a|b");
  expect(row.querySelector('[data-testid="pick"]')!.textContent).toContain("대중교통 39분 · 환승 1회");
  expect(row.querySelector('[data-testid="fixed-badge"]')!.textContent).toBe("보정함");
  expect(row.querySelector('[data-testid="estimate-badge"]')).toBeNull();
  expect(row.querySelector('[data-testid="leg-link"]')!.textContent).toContain("대중교통 길찾기"); // 길찾기 링크는 그대로
  expect(row.querySelector('[data-testid="fix-leg-btn"]')).toBeNull();
  expect(row.querySelector('[data-testid="fixed-route"]')!.textContent).toBe("가나역 → 마바역");
  expect(row.querySelector('[data-testid="pick"]')!.textContent).not.toMatch(/km/); // 거리(km) 없음
  expect(legRow("0|b|c").querySelector('[data-testid="pick"]')!.textContent).toContain("대중교통 약 15분"); // 다른 줄은 그대로
  expect(bannerText(w)).toBe(sp("대중교통 1구간이 추정값이에요 실제 정보로 보정하기"));
  expect(w.get('[data-testid="fix-status"]').text()).toBe("장소a → 장소b 구간을 보정했어요. 대중교통 39분이에요. 남은 추정 구간은 1곳이에요.");
  // 패널은 다음 구간으로(초점은 제목)
  await vi.waitFor(() => expect(w.get('[data-testid="fix-leg"]').text()).toBe("장소b → 장소c"));
  expect(w.get('[data-testid="fix-left"]').text()).toBe("남은 추정 구간 1곳");
  expect(w.find('[data-testid="fix-paste"]').exists()).toBe(true);
  // 자세히 토글
  await w.get('[data-testid="fix-detail-btn"]').trigger("click");
  const d = w.get('[data-testid="fix-detail"]');
  expect(w.get('[data-testid="fix-detail-btn"]').attributes("aria-expanded")).toBe("true");
  expect(w.get('[data-testid="fix-detail-btn"]').attributes("aria-label")).toBe("장소a → 장소b 구간 자세히");
  expect(d.text()).toContain("타는 곳 가나역 · 3번 승강장");
  expect(d.text()).toContain("도보 4분 · 250m");
  expect(d.text()).toContain("요금 ¥420");
  expect(d.text()).toContain("출처: 가상데이터 - 대중교통 데이터 생산자");
  await w.get('[data-testid="fix-detail-btn"]').trigger("click");
  expect(w.find('[data-testid="fix-detail"]').exists()).toBe(false);
});

it("확정(움직임 있음): 칩 둘이 날아가는 동안 줄은 그대로, 닿으면 바뀐다 · 날아가는 중 닫으면 즉시 최종 상태", async () => {
  const w = await toResult();
  await w.get('[data-testid="fix-banner-btn"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  await paste(w, TEXT_TRANSIT);
  vi.useFakeTimers();
  await w.get('[data-testid="fix-confirm"]').trigger("click");
  const chips = [...document.querySelectorAll('[data-testid="fly-chip"]')];
  expect(chips.map((c) => c.textContent)).toEqual(["39분", "환승 1회"]);
  expect(chips.map((c) => (c as HTMLElement).style.transitionDelay)).toEqual(["0ms", "80ms"]); // 80ms 간격
  expect(legRow("0|a|b").querySelector('[data-testid="pick"]')!.textContent).toContain("대중교통 약 15분"); // 닿기 전
  await vi.advanceTimersByTimeAsync(600 + 80);
  expect(document.querySelector('[data-testid="fly-chip"]')).toBeNull();
  expect(legRow("0|a|b").querySelector('[data-testid="pick"]')!.textContent).toContain("대중교통 39분");
  // 다음 구간: 설정 시간(240ms) 뒤에 패널이 넘어간다
  expect(w.get('[data-testid="fix-leg"]').text()).toBe("장소a → 장소b");
  await vi.advanceTimersByTimeAsync(240);
  expect(w.get('[data-testid="fix-leg"]').text()).toBe("장소b → 장소c");
  // 두 번째는 날아가는 중에 ✕: 즉시 최종 상태로
  await paste(w, TEXT_DIRECT);
  await w.get('[data-testid="fix-confirm"]').trigger("click");
  expect(document.querySelector('[data-testid="fly-chip"]')).not.toBeNull();
  await w.get('[data-testid="fix-close"]').trigger("click");
  expect(document.querySelector('[data-testid="fly-chip"]')).toBeNull();
  expect(legRow("0|b|c").querySelector('[data-testid="pick"]')!.textContent).toContain("대중교통 21분 · 환승 없음");
  expect(fixPanel()).toBeNull();
});

it("모두 보정하면 배너가 완료 문구로 바뀌고 3초 머문 뒤 접혀 사라지며, 패널이 닫히고 초점은 방금 보정한 구간 줄로 간다", async () => {
  const w = await toResult();
  await w.get('[data-testid="fix-leg-btn"]').trigger("click"); // 첫 구간
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  vi.useFakeTimers();
  await paste(w, TEXT_WALK); // 도보만
  await w.get('[data-testid="fix-confirm"]').trigger("click");
  await vi.advanceTimersByTimeAsync(680 + 240);
  expect(legRow("0|a|b").querySelector('[data-testid="pick"]')!.textContent).toContain("도보 9분 · 620m");
  expect(legRow("0|a|b").querySelector('[data-testid="fixed-route"]')).toBeNull(); // 도보만이면 둘째 줄 없음
  await paste(w, TEXT_DIRECT);
  await w.get('[data-testid="fix-confirm"]').trigger("click");
  await vi.advanceTimersByTimeAsync(680 + 240);
  expect(fixPanel()).toBeNull();
  expect(bannerText(w)).toBe(sp("대중교통 2구간을 모두 보정했어요"));
  expect(w.get('[data-testid="fix-status"]').text()).toContain("대중교통 2구간을 모두 보정했어요.");
  expect(document.activeElement).toBe(legRow("0|b|c").querySelector('[data-testid="pick"]'));
  await vi.advanceTimersByTimeAsync(2700);
  expect(w.find('[data-testid="fix-banner"]').exists()).toBe(true);
  await vi.advanceTimersByTimeAsync(100);
  expect(w.get('[data-testid="fix-banner-wrap"]').classes()).toContain("hiding"); // 3초 뒤 높이 접힘(M9)
  await vi.advanceTimersByTimeAsync(240);
  expect(w.find('[data-testid="fix-banner"]').exists()).toBe(false);
});

it("[다른 곳으로 바꾸기]: 같은 from→to 구간의 보정만 유지하고 나머지는 추정으로 돌아가 알림, 배너가 다시 나온다", async () => {
  media({ reduce: true });
  const w = await toResult();
  for (let i = 0; i < 2; i++) { // 두 구간 모두 보정
    if (i === 0) await w.get('[data-testid="fix-banner-btn"]').trigger("click");
    await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
    await paste(w, TEXT_DIRECT);
    await w.get('[data-testid="fix-confirm"]').trigger("click");
    await flushPromises();
  }
  await vi.waitFor(() => expect(fixPanel()).toBeNull());
  expect(bannerText(w)).toBe(sp("대중교통 2구간을 모두 보정했어요"));
  await w.findAll('[data-testid="replace"]')[2].trigger("click"); // 장소c → 장소x
  await w.get('[data-testid="replace-dislike"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="replace-status"]').text()).toContain("장소x"));
  expect(legRow("0|a|b").querySelector('[data-testid="fixed-badge"]')).not.toBeNull(); // 안 바뀐 구간은 유지
  expect(legRow("0|b|x").querySelector('[data-testid="estimate-badge"]')).not.toBeNull(); // 바뀐 구간은 추정으로
  // 한 읽기 영역에서 바꾸기 결과 알림 뒤에 이어 읽는다(순서 보장)
  expect(w.get('[data-testid="replace-status"]').text()).toMatch(/바뀌었어요\. 장소를 바꿔서 일부 구간의 보정이 사라졌어요\. 추정 구간은 1곳이에요\.$/);
  expect(bannerText(w)).toContain(sp("대중교통 1구간이 추정값이에요"));
});

it("새 추천([다시 추천])이면 보정 값을 모두 버리고 새 추정 수로 배너를 다시 보인다", async () => {
  media({ reduce: true });
  const w = await toResult();
  await w.get('[data-testid="fix-leg-btn"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  await paste(w, TEXT_DIRECT);
  await w.get('[data-testid="fix-confirm"]').trigger("click");
  await flushPromises();
  events = singleEvents("r2");
  await w.get('[data-testid="again"]').trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="result"]').exists()).toBe(true));
  await vi.waitFor(() => expect(bannerText(w)).toContain(sp("대중교통 2구간이 추정값이에요")));
  expect(w.findAll('[data-testid="fixed-badge"]')).toHaveLength(0);
  expect(fixPanel()).toBeNull();
});

it("패널이 열려 있는 동안 별점 묻기 창은 나중으로 미루고 닫으면 보인다", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const w = await toResult();
  await w.get('[data-testid="fix-banner-btn"]').trigger("click");
  await flushPromises();
  expect(fixPanel()).not.toBeNull();
  await vi.advanceTimersByTimeAsync(FEEDBACK_PROMPT_DELAY_MS + 100);
  expect(w.find('[data-testid="fb-prompt"]').exists()).toBe(false);
  await w.get('[data-testid="fix-close"]').trigger("click");
  await flushPromises();
  expect(w.find('[data-testid="fb-prompt"]').exists()).toBe(true);
});

it("여러 날: 배너 수는 모든 날의 합, 버튼은 첫 남은 구간의 일차 탭으로 바꿔 열고 [다음 구간]은 날을 넘나든다", async () => {
  events = multiEvents();
  const w = await toResult();
  expect(w.get('[data-testid="tab-all"]').attributes("aria-selected")).toBe("true");
  expect(bannerText(w)).toContain(sp("대중교통 2구간이 추정값이에요")); // [전체] 탭에서도 같은 수
  // 배너가 날짜 탭 바 위에 있다
  expect(w.get('[data-testid="fix-banner"]').element.compareDocumentPosition(w.get('[data-testid="day-tabs"]').element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  await w.get('[data-testid="fix-banner-btn"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  expect(w.get('[data-testid="tab-1"]').attributes("aria-selected")).toBe("true");
  expect(w.get('[data-testid="fix-leg"]').text()).toBe("장소a → 장소b");
  await w.get('[data-testid="fix-next"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="tab-2"]').attributes("aria-selected")).toBe("true"));
  expect(w.get('[data-testid="fix-leg"]').text()).toBe("장소c → 장소d");
  expect(w.get('[data-testid="tab-status"]').text()).toContain("2일차");
  // 보정은 날짜 탭을 옮겨도 유지된다
  media({ reduce: true });
});

it("칩이 날아가는 중에 새 추천이 오면 그 값은 새 결과에 쓰이지 않는다", async () => {
  const w = await toResult();
  await w.get('[data-testid="fix-leg-btn"]').trigger("click");
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  await paste(w, TEXT_DIRECT);
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  await w.get('[data-testid="fix-confirm"]').trigger("click");
  expect(document.querySelector('[data-testid="fly-chip"]')).not.toBeNull();
  vi.useRealTimers();
  events = singleEvents("r2");
  await w.get('[data-testid="again"]').trigger("click");
  await vi.waitFor(() => expect(w.find('[data-testid="result"]').exists()).toBe(true));
  await new Promise((r) => setTimeout(r, 900)); // 날아가던 칩의 시간이 지나도
  expect(w.findAll('[data-testid="fixed-badge"]')).toHaveLength(0);
  expect(document.querySelector('[data-testid="fly-chip"]')).toBeNull();
});

it("같은 추천에서 장소를 바꿔 지금 구간이 사라지면, 날아가던 칩은 옛 구간에 보정을 넣지 않는다", async () => {
  replaceResponse = {
    rec_id: "r1", replaced_id: "b", place: place("x"), intro: { type: "intro", id: "x", text: "새 소개", basis: "template", attribution: null },
    route: { type: "route", order: ["a", "x", "c"], legs: [walk("start", "a"), transit("a", "x"), transit("x", "c")], start: START },
  };
  const w = await toResult();
  await w.get('[data-testid="fix-leg-btn"]').trigger("click"); // a→b
  await vi.waitFor(() => expect(fixPanel()).not.toBeNull());
  await paste(w, TEXT_DIRECT);
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  await w.get('[data-testid="fix-confirm"]').trigger("click"); // 칩이 날아가는 중
  expect(document.querySelector('[data-testid="fly-chip"]')).not.toBeNull();
  vi.useRealTimers();
  await w.findAll('[data-testid="replace"]')[1].trigger("click"); // 장소b → 장소x
  await w.get('[data-testid="replace-dislike"]').trigger("click");
  await vi.waitFor(() => expect(w.get('[data-testid="replace-status"]').text()).toContain("장소x"));
  await new Promise((r) => setTimeout(r, 900));
  expect(w.findAll('[data-testid="fixed-badge"]')).toHaveLength(0); // a→x, x→c 모두 추정 그대로
  expect(document.querySelector('[data-testid="fly-chip"]')).toBeNull();
});
