// @vitest-environment happy-dom
// D-081 지도에서 꼭 갈 곳 고르기 창: 상태 ①~⑫와 선택 동작. 구글은 가짜 PlacePicker로 바꾼다(실제 구글 호출 없음).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import type { PickedPlace, PlacePicker, PlaceSuggestion } from "@ai-travel/core";
import CustomPlaceDialog from "../src/CustomPlaceDialog.vue";

const CENTER = { lat: 34.67, lng: 135.5 };
const DT: PickedPlace = { name: "도톤보리", lat: 34.6687, lng: 135.5013, google_place_id: "ChIJdt" };
let wrapper: VueWrapper | undefined;
let picker: PlacePicker & { clicked?: (load: () => Promise<PickedPlace>) => void };
let searchImpl: (q: string) => Promise<PlaceSuggestion[]>;
let pickImpl: () => Promise<PickedPlace>;
let factory: ReturnType<typeof vi.fn>;
let createImpl: () => Promise<PlacePicker>;
let authFail: (() => void) | undefined;

const sug = (main = "도톤보리"): PlaceSuggestion => ({ main, secondary: "오사카", pick: () => pickImpl() });

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_KEY", "k");
  vi.stubEnv("VITE_GOOGLE_PICKER_MAP_ID", "m");
  searchImpl = async () => [sug()];
  pickImpl = async () => DT;
  picker = { search: (q) => searchImpl(q), show: vi.fn(), clearPin: vi.fn(), recenter: vi.fn(), endSession: vi.fn(), destroy: vi.fn() };
  createImpl = async () => picker;
  factory = vi.fn(async (_el: HTMLElement, o: { onPlaceClick?: PlacePicker["search"] extends never ? never : (l: () => Promise<PickedPlace>) => void; onAuthFailure?: () => void }) => {
    picker.clicked = o.onPlaceClick;
    authFail = o.onAuthFailure;
    return createImpl();
  });
  Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
});
afterEach(() => { wrapper?.unmount(); wrapper = undefined; vi.useRealTimers(); vi.unstubAllEnvs(); });

async function openIt(props: Record<string, unknown> = {}) {
  wrapper = mount(CustomPlaceDialog, { props: { center: CENTER, picked: [], factory, ...props }, attachTo: document.body });
  (wrapper.vm as unknown as { open: (o: HTMLElement | null) => void }).open(null);
  await flushPromises();
}
const text = (id: string) => wrapper!.find(`[data-testid="${id}"]`).text();
const select = () => wrapper!.find('[data-testid="pick-select"]');
async function type(q: string) {
  const input = wrapper!.find('[data-testid="pick-input"]');
  await input.setValue(q);
  await vi.advanceTimersByTimeAsync(300);
  await flushPromises();
}

it("① 열기 전에는 지도 코드를 부르지 않고, 열면 한 번만 만든다(닫고 다시 열어도 재사용)", async () => {
  wrapper = mount(CustomPlaceDialog, { props: { center: CENTER, picked: [], factory }, attachTo: document.body });
  expect(factory).not.toHaveBeenCalled();
  const vm = wrapper.vm as unknown as { open: (o: HTMLElement | null) => void };
  vm.open(null); await flushPromises();
  expect(factory).toHaveBeenCalledTimes(1);
  wrapper.find("dialog").element.dispatchEvent(new Event("close"));
  vm.open(null); await flushPromises();
  expect(factory).toHaveBeenCalledTimes(1);
});

it("② 불러오는 중 → ④ 준비됨: 안내와 비활성 선택 버튼", async () => {
  let done!: (p: PlacePicker) => void;
  createImpl = () => new Promise((r) => { done = r; });
  await openIt();
  expect(text("pick-state")).toBe("지도를 불러오는 중…");
  expect(wrapper!.find('[data-testid="pick-input"]').attributes("disabled")).toBeDefined();
  expect(text("pick-status")).toBe("지도를 불러오는 중…");
  done(picker); await flushPromises();
  expect(wrapper!.find('[data-testid="pick-state"]').exists()).toBe(false);
  expect(text("pick-bar")).toContain("검색하거나 지도의 장소 아이콘을 눌러 골라 주세요.");
  expect(select().attributes("aria-disabled")).toBe("true");
});

it("③ 8초가 넘으면 느림 문구로 바뀐다(자동 재시도 없음)", async () => {
  createImpl = () => new Promise(() => {});
  await openIt();
  await vi.advanceTimersByTimeAsync(8100);
  expect(text("pick-state")).toBe("지도를 불러오는 데 시간이 걸리고 있어요. 잠시만 기다려 주세요.");
  expect(factory).toHaveBeenCalledTimes(1);
});

it("⑩ 불러오기 실패 → [다시 시도]로 다시 불러온다", async () => {
  createImpl = async () => { throw new Error("net"); };
  await openIt();
  expect(text("pick-state")).toContain("지도를 불러오지 못했어요. 연결을 확인하고 다시 시도해 주세요.");
  createImpl = async () => picker;
  await wrapper!.find('[data-testid="pick-retry"]').trigger("click");
  await flushPromises();
  expect(factory).toHaveBeenCalledTimes(2);
  expect(wrapper!.find('[data-testid="pick-state"]').exists()).toBe(false);
});

it("⑪ 오프라인이면 불러오기를 시도하지 않고 바로 안내, 연결이 돌아와도 자동으로 부르지 않는다", async () => {
  Object.defineProperty(navigator, "onLine", { value: false, configurable: true });
  await openIt();
  expect(factory).not.toHaveBeenCalled();
  expect(text("pick-state")).toContain("인터넷에 연결되어 있지 않아요. 연결한 뒤 다시 시도해 주세요.");
  Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
  window.dispatchEvent(new Event("online")); await flushPromises();
  expect(factory).not.toHaveBeenCalled();
  await wrapper!.find('[data-testid="pick-retry"]').trigger("click"); await flushPromises();
  expect(factory).toHaveBeenCalledTimes(1);
});

it("⑫ 지도 키·지도 ID가 없거나 인증이 실패하면 '지금은 지도에서 고를 수 없어요'(다시 시도 없음)", async () => {
  vi.stubEnv("VITE_GOOGLE_PICKER_MAP_ID", "");
  await openIt();
  expect(factory).not.toHaveBeenCalled();
  expect(text("pick-state")).toBe("지금은 지도에서 고를 수 없어요. 장소 이름으로 찾아 주세요.");
  expect(wrapper!.find('[data-testid="pick-retry"]').exists()).toBe(false);
  wrapper!.unmount();
  vi.stubEnv("VITE_GOOGLE_PICKER_MAP_ID", "m");
  await openIt();
  authFail!(); await flushPromises();
  expect(text("pick-state")).toBe("지금은 지도에서 고를 수 없어요. 장소 이름으로 찾아 주세요.");
});

it("⑤ 검색 결과 없음 · ⑥ 검색 오류", async () => {
  await openIt();
  searchImpl = async () => [];
  await type("없는곳");
  expect(text("pick-search-msg")).toBe("'없는곳'에 맞는 장소를 찾지 못했어요. 다르게 써 보세요.");
  searchImpl = async () => { throw new Error("x"); };
  await type("에러");
  expect(text("pick-search-msg")).toBe("장소를 불러오지 못했어요. 잠시 뒤 다시 입력해 주세요.");
  expect(text("pick-status")).toContain("장소를 불러오지 못했어요.");
});

it("⑦ 제안을 고르면 핀·아래 바·활성 선택 버튼, [이 장소 선택]이면 칩 값을 내보내고 창이 닫힌다", async () => {
  await openIt();
  await type("도톤");
  expect(wrapper!.findAll('[role="option"]')).toHaveLength(1);
  await wrapper!.find('[role="option"]').trigger("click"); await flushPromises();
  expect(picker.show).toHaveBeenCalledWith({ lat: DT.lat, lng: DT.lng });
  expect(text("pick-bar")).toContain("선택한 장소");
  expect(text("pick-bar")).toContain("도톤보리");
  expect(text("pick-status")).toBe("선택한 장소: 도톤보리");
  expect(select().attributes("aria-disabled")).toBeUndefined();
  await select().trigger("click");
  const [pickedValue] = wrapper!.emitted("choose")![0] as [Record<string, unknown>];
  expect(pickedValue).toMatchObject({ custom: true, name_ko: "도톤보리", lat: DT.lat, lng: DT.lng, google_place_id: "ChIJdt" });
});

it("지도 아이콘을 누르면 '불러오는 중…' 뒤 선택됨, 실패하면 ⑧ 안내", async () => {
  await openIt();
  let finish!: (p: PickedPlace) => void;
  picker.clicked!(() => new Promise((r) => { finish = r; }));
  await flushPromises();
  expect(text("pick-bar")).toContain("불러오는 중…");
  expect(select().attributes("aria-disabled")).toBe("true");
  finish(DT); await flushPromises();
  expect(text("pick-bar")).toContain("도톤보리");
  picker.clicked!(async () => { throw new Error("x"); });
  await flushPromises();
  expect(text("pick-bar")).toContain("이 장소의 정보를 불러오지 못했어요. 다른 곳을 눌러 보세요.");
  expect(select().attributes("aria-disabled")).toBe("true");
});

it("이름을 정리하면 1~60자가 아닌 장소는 고를 수 없다", async () => {
  pickImpl = async () => ({ ...DT, name: "https://example.com" });
  await openIt();
  await type("x");
  await wrapper!.find('[role="option"]').trigger("click"); await flushPromises();
  expect(text("pick-bar")).toContain("이 장소는 고를 수 없어요. 다른 곳을 눌러 보세요.");
  expect(select().attributes("aria-disabled")).toBe("true");
});

it("⑨ 이미 고른 곳(같은 구글 번호나 공백·대소문자만 다른 이름)은 선택 버튼이 꺼진다", async () => {
  const dup = { id: "custom:x", custom: true as const, name_ko: "도톤  보리", lat: 1, lng: 2, google_place_id: null };
  await openIt({ picked: [dup] });
  pickImpl = async () => ({ ...DT, lat: 1, lng: 2, google_place_id: null, name: "도톤보리" });
  await type("x");
  await wrapper!.find('[role="option"]').trigger("click"); await flushPromises();
  expect(text("pick-bar")).toContain("이미 꼭 갈 곳에 넣은 곳이에요.");
  expect(select().attributes("aria-disabled")).toBe("true");
});

it("Esc는 두 단계: 제안 목록이 열려 있으면 목록만 닫고(입력 글자 유지), 아니면 창을 닫는다", async () => {
  await openIt();
  await type("도톤");
  const input = wrapper!.find('[data-testid="pick-input"]');
  await input.trigger("keydown", { key: "Escape" });
  expect(wrapper!.find('[role="listbox"]').exists()).toBe(false);
  expect((input.element as HTMLInputElement).value).toBe("도톤");
  const cancel = new Event("cancel", { cancelable: true });
  wrapper!.find("dialog").element.dispatchEvent(cancel);
  expect(cancel.defaultPrevented).toBe(false); // 목록이 닫혀 있으니 창은 닫힌다
  await type("도톤");
  const cancel2 = new Event("cancel", { cancelable: true });
  wrapper!.find("dialog").element.dispatchEvent(cancel2);
  expect(cancel2.defaultPrevented).toBe(true); // 목록이 열려 있으면 취소를 막고 목록만 닫는다
  await flushPromises();
  expect(wrapper!.find('[role="listbox"]').exists()).toBe(false);
});

it("닫고 다시 열면 고른 장소는 비어 있고 핀이 지워지며, 도시가 바뀌었으면 새 중심으로 맞춘다", async () => {
  await openIt();
  await type("도톤");
  await wrapper!.find('[role="option"]').trigger("click"); await flushPromises();
  wrapper!.find("dialog").element.dispatchEvent(new Event("close"));
  expect(picker.clearPin).toHaveBeenCalled();
  await wrapper!.setProps({ center: { lat: 35.68, lng: 139.76 } });
  (wrapper!.vm as unknown as { open: (o: null) => void }).open(null); await flushPromises();
  expect(picker.recenter).toHaveBeenCalledWith({ lat: 35.68, lng: 139.76 }, expect.any(Number));
  expect(text("pick-bar")).toContain("검색하거나 지도의 장소 아이콘을 눌러 골라 주세요.");
});

it("창 이름은 제목에 잇고, 닫기·선택·검색칸은 44px 규칙의 클래스를 쓴다", async () => {
  await openIt();
  const dlg = wrapper!.find("dialog");
  expect(dlg.attributes("aria-labelledby")).toBe("pick-title");
  expect(wrapper!.find("#pick-title").text()).toBe("지도에서 꼭 갈 곳 고르기");
  expect(wrapper!.find('[data-testid="pick-map"]').attributes("aria-label")).toBe("장소 고르기 지도");
  expect(wrapper!.find('[data-testid="pick-input"]').attributes("aria-label")).toBe("지도 장소 검색");
  expect(wrapper!.find('[data-testid="pick-input"]').attributes("placeholder")).toBe("지도에서 장소 찾기");
  expect(wrapper!.find('[data-testid="pick-close"]').classes()).toContain("pick-btn");
  expect(wrapper!.find('[data-testid="pick-select"]').classes()).toContain("pick-ok");
  expect(wrapper!.find('[data-testid="pick-input"]').classes()).toContain("pick-input");
});

it("창을 닫으면 자동완성 세션을 끝내고, 창이 없어지면 처리기를 해제한다", async () => {
  await openIt();
  wrapper!.find("dialog").element.dispatchEvent(new Event("close"));
  expect(picker.endSession).toHaveBeenCalled();
  wrapper!.unmount(); wrapper = undefined;
  expect(picker.destroy).toHaveBeenCalled();
});

it("장소 쿼터 초과로 검색이 실패하면 ⑫ 지도 쓸 수 없음 상태로 바뀐다(다시 시도 없음)", async () => {
  searchImpl = async () => { throw new Error("RESOURCE_EXHAUSTED: Quota exceeded"); };
  await openIt();
  await type("도톤");
  expect(text("pick-state")).toBe("지금은 지도에서 고를 수 없어요. 장소 이름으로 찾아 주세요.");
  expect(wrapper!.find('[data-testid="pick-retry"]').exists()).toBe(false);
});

it("장소 쿼터 초과로 장소 정보 불러오기가 실패해도 ⑫ 상태로 바뀐다", async () => {
  await openIt();
  picker.clicked!(async () => { throw Object.assign(new Error("x"), { status: 429 }); });
  await flushPromises();
  expect(text("pick-state")).toBe("지금은 지도에서 고를 수 없어요. 장소 이름으로 찾아 주세요.");
});

it("⑩ 불러오기 실패하면 초점이 상태 문구로 가고, [다시 시도]를 눌러도 body로 빠지지 않는다", async () => {
  createImpl = async () => { throw new Error("net"); };
  await openIt();
  const state = wrapper!.find('[data-testid="pick-state"]').element;
  expect(state.getAttribute("tabindex")).toBe("-1");
  expect(document.activeElement).toBe(state);
  createImpl = () => new Promise(() => {}); // 다시 불러오는 중
  await wrapper!.find('[data-testid="pick-retry"]').trigger("click");
  await flushPromises();
  expect(document.activeElement).not.toBe(document.body);
  expect(wrapper!.find("dialog").element.contains(document.activeElement)).toBe(true);
});

it("키보드만으로: ↓로 제안을 고르고 Enter로 확정하면 선택된다(검색칸이 지도 누르기의 대체)", async () => {
  await openIt();
  await type("도톤");
  const input = wrapper!.find('[data-testid="pick-input"]');
  await input.trigger("keydown", { key: "ArrowDown" });
  expect(input.attributes("aria-activedescendant")).toBe("pick-opt-0");
  await input.trigger("keydown", { key: "Enter" });
  await flushPromises();
  expect(text("pick-bar")).toContain("도톤보리");
  expect(select().attributes("aria-disabled")).toBeUndefined();
});

it("제안을 고른 뒤에는 늦게 도착한 옛 검색 응답이 목록을 다시 열지 않는다", async () => {
  await openIt();
  await type("도톤");
  let late!: (l: PlaceSuggestion[]) => void;
  searchImpl = () => new Promise((r) => { late = r; });
  const input = wrapper!.find('[data-testid="pick-input"]');
  await input.setValue("도톤보");
  await vi.advanceTimersByTimeAsync(300); // 새 검색이 나갔지만 아직 응답 없음
  await wrapper!.find('[role="option"]').trigger("click"); await flushPromises();
  late([sug("옛 결과")]); await flushPromises();
  expect(wrapper!.find('[role="listbox"]').exists()).toBe(false);
});
