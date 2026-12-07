import { describe, expect, it } from "vitest";
import { renderTurnstile } from "../src/turnstile";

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
});
