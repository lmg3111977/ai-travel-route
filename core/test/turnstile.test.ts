import { describe, expect, it, vi } from "vitest";
import { renderTurnstile } from "../src/turnstile";

async function freshModule() { // 모듈 안 로딩 상태(loading)를 시험마다 비운다
  vi.resetModules();
  return (await import("../src/turnstile")).renderTurnstile;
}

function fakeWin() {
  const calls: string[] = [];
  let opts: Record<string, (x?: string) => void> = {};
  const api = {
    render: (_el: unknown, o: Record<string, unknown>) => { opts = o as typeof opts; calls.push(`render:${o.sitekey}`); return "w1"; },
    remove: (id: string) => calls.push(`remove:${id}`),
  };
  return { win: { turnstile: api, document: {} as Document }, calls, fire: (k: string, v?: string) => opts[k](v) };
}

describe("renderTurnstile", () => {
  it("passes token on success and clears it on expiry and error", async () => {
    const { win, calls, fire } = fakeWin();
    const tokens: (string | null)[] = [];
    const w = await renderTurnstile({} as HTMLElement, "1x00000000000000000000AA", (t) => tokens.push(t), win);
    fire("callback", "tok-1");
    fire("expired-callback");
    fire("error-callback");
    w.remove();
    expect(tokens).toEqual(["tok-1", null, null]);
    expect(calls).toEqual(["render:1x00000000000000000000AA", "remove:w1"]);
  });

  it("retries loading the script on the next mount after a load failure", async () => {
    const renderTurnstile = await freshModule();
    const scripts: { src?: string; onload?: () => void; onerror?: () => void }[] = [];
    const win: { turnstile?: unknown; document: Document } = {
      document: {
        createElement: () => { const s = {}; scripts.push(s); return s; },
        head: { appendChild: () => {} },
      } as unknown as Document,
    };
    const first = renderTurnstile({} as HTMLElement, "k", () => {}, win as never);
    scripts[0].onerror!();                                   // 광고 차단·네트워크 오류
    await expect(first).rejects.toThrow(/불러오지 못했습니다/);
    const second = renderTurnstile({} as HTMLElement, "k", () => {}, win as never);
    expect(scripts).toHaveLength(2);                         // 실패를 기억하지 않고 새로 붙인다
    win.turnstile = { render: () => "w2", remove: () => {} };
    scripts[1].onload!();
    await expect(second).resolves.toHaveProperty("remove");
  });

  it("fails when the script loads but turnstile is missing", async () => {
    const renderTurnstile = await freshModule();
    const scripts: { onload?: () => void }[] = [];
    const win = {
      document: { createElement: () => { const s = {}; scripts.push(s); return s; }, head: { appendChild: () => {} } },
    };
    const p = renderTurnstile({} as HTMLElement, "k", () => {}, win as never);
    scripts[0].onload!();
    await expect(p).rejects.toThrow(/Turnstile/);
  });
});
