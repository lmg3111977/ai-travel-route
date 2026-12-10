// @vitest-environment happy-dom
// 약관·방침 개정 고지(2026-12-10): 시행일(2026-12-18, 서울) 전에는 이전판 + 안내 상자 + 푸터 꼬리표, 시행일부터는 새 판 + 이전판 링크.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import App from "../src/App.vue";

let wrapper: VueWrapper | undefined;
const BEFORE = new Date("2026-12-17T23:59:00+09:00"); // 시행 전날 밤(서울)
const AFTER = new Date("2026-12-18T00:00:00+09:00"); // 시행일 0시(서울)

beforeEach(() => {
  vi.stubEnv("VITE_API_BASE_URL", "http://api.test");
  vi.stubGlobal("fetch", vi.fn(async () => new Response("[]", { status: 200 })));
});
afterEach(() => {
  wrapper?.unmount();
  wrapper = undefined;
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  history.pushState({}, "", "/");
});

async function openAt(path: string, now: Date) {
  vi.setSystemTime(now);
  history.pushState({}, "", path);
  wrapper = mount(App, { attachTo: document.body });
  await flushPromises();
  return wrapper.get('[data-testid="legal"]');
}

it.each([
  ["/terms", "약관", "일본 오사카 당일 여행 루트", "여행 루트(장소 순서"],
  ["/privacy", "방침", "이 방침은 2026년 12월 9일부터 적용합니다.", "별점이 3점 이하일 때 적은 글"],
])("시행 전(%s·%s): 이전판이 본문 → 안내 상자 버튼으로 새 판 → 다시 이전판", async (path, noun, oldWord, newWord) => {
  const page = await openAt(path, BEFORE);
  const note = page.get('[data-testid="legal-note"]');
  expect(note.attributes("role")).toBe("note"); // 알림(alert)이 아님
  expect(note.text()).toContain("12월 18일부터 바뀝니다");
  expect(note.text()).toContain("바뀌는 내용");
  expect(note.findAll("li").length).toBeGreaterThanOrEqual(2);
  expect(page.text()).toContain(oldWord);
  expect(page.text()).not.toContain("2026년 12월 18일 개정판"); // 새 판의 부칙·13절 문장은 아직 안 보임
  expect(page.find('[data-testid="legal-to-prev"]').exists()).toBe(false); // 맨 아래 이전판 링크는 시행일부터

  const toNew = note.get('[data-testid="legal-to-new"]');
  expect(toNew.text()).toBe(`바뀐 ${noun} 보기`);
  expect(toNew.element.tagName).toBe("BUTTON");
  await toNew.trigger("click");
  await flushPromises();
  expect(page.text()).toContain(newWord);
  expect(page.text()).toContain("2026년 12월 18일 개정판을 적용합니다");
  expect(document.activeElement).toBe(page.get("h2").element); // 초점은 본문 제목으로
  const toCurrent = page.get('[data-testid="legal-to-current"]');
  expect(toCurrent.text()).toBe(`지금 ${noun} 보기`);
  await toCurrent.trigger("click");
  await flushPromises();
  expect(page.text()).toContain(oldWord);
  expect(document.activeElement).toBe(page.get("h2").element);
});

it.each([
  ["/terms", "약관", "일본 오사카 당일 여행 루트"],
  ["/privacy", "방침", "이 방침은 2026년 12월 9일부터 적용합니다."],
])("시행일부터(%s·%s): 새 판이 본문, 안내 상자 없음, 맨 아래 링크로 이전판 → 다시 새 판", async (path, noun, oldWord) => {
  const page = await openAt(path, AFTER);
  expect(page.find('[data-testid="legal-note"]').exists()).toBe(false);
  expect(page.text()).toContain("2026년 12월 9일부터 적용했고, 2026년 12월 18일 개정판을 적용합니다");
  expect(page.text()).not.toContain(oldWord);
  const prev = page.get('[data-testid="legal-to-prev"]');
  expect(prev.text()).toBe(`이전 ${noun}(2026년 12월 9일판) 보기`);
  await prev.trigger("click");
  await flushPromises();
  expect(page.text()).toContain(oldWord);
  expect(page.get('[data-testid="legal-note"]').text()).toContain(`이전 ${noun}(2026년 12월 9일판)입니다`);
  expect(document.activeElement).toBe(page.get("h2").element);
  await page.get('[data-testid="legal-to-current"]').trigger("click");
  await flushPromises();
  expect(page.find('[data-testid="legal-note"]').exists()).toBe(false);
  expect(page.text()).not.toContain(oldWord);
});

it("방침 시행 전 안내 상자에 7절(지도 고르기 검색어·장소 직접 전달) 변경 요약이 보임", async () => {
  const page = await openAt("/privacy", BEFORE);
  const note = page.get('[data-testid="legal-note"]');
  expect(note.text()).toContain("7절:");
  expect(note.text()).toContain("검색어와 고른 장소");
  expect(page.text()).not.toContain("입력한 검색어와 고른 장소 정보"); // 본문은 아직 이전판
});

it("푸터 링크 옆 꼬리표: 시행 전 \"(12월 18일 변경)\", 시행일부터 없음", async () => {
  await openAt("/terms", BEFORE);
  for (const id of ["terms-link", "privacy-link"]) expect(wrapper!.get(`[data-testid="${id}"] .chg`).text()).toBe("(12월 18일 변경)");
  wrapper!.unmount();
  await openAt("/terms", AFTER);
  expect(wrapper!.find(".chg").exists()).toBe(false);
});

it("메인 화면 바닥 링크에도 같은 꼬리표(시행 전만)", async () => {
  vi.setSystemTime(BEFORE);
  wrapper = mount(App, { attachTo: document.body });
  await flushPromises();
  expect(wrapper.get('[data-testid="terms-link"]').text()).toBe("이용약관(12월 18일 변경)");
  expect(wrapper.get('[data-testid="privacy-link"]').text()).toContain("(12월 18일 변경)");
});
