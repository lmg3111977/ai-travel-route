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
    fire("timeout-callback"); // 사람 확인 상자를 풀지 않고 시간이 지남
    w.remove();
    expect(tokens).toEqual(["tok-1", null, null, null]);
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

describe("renderTurnstile 숨은 검사(D-054 ⑯)", () => {
  it("hidden이면 execute 모드·필요할 때만 보이게 그리고, execute()는 두 번째부터 reset 뒤 다시 실행한다", async () => {
    const calls: string[] = [];
    let opts: Record<string, unknown> = {};
    const el = {} as HTMLElement;
    const api = {
      render: (_el: unknown, o: Record<string, unknown>) => { opts = o; return "w1"; },
      remove: () => {},
      execute: (target: unknown) => calls.push(target === el ? "execute:el" : "execute:?"),
      reset: (id: string) => calls.push(`reset:${id}`),
    };
    const w = await renderTurnstile(el, "k", () => {}, { turnstile: api, document: {} as Document }, { hidden: true });
    expect(opts).toMatchObject({ sitekey: "k", execution: "execute", appearance: "interaction-only" });
    w.execute();
    w.execute();
    expect(calls).toEqual(["execute:el", "reset:w1", "execute:el"]);
  });

  it("hidden이 아니면 예전처럼 바로 검사하는 위젯을 그린다", async () => {
    let opts: Record<string, unknown> = {};
    const api = { render: (_el: unknown, o: Record<string, unknown>) => { opts = o; return "w1"; }, remove: () => {} };
    await renderTurnstile({} as HTMLElement, "k", () => {}, { turnstile: api, document: {} as Document });
    expect(opts).not.toHaveProperty("execution");
    expect(opts).not.toHaveProperty("appearance");
  });
});
