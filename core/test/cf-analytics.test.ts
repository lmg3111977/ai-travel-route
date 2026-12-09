import { describe, expect, it } from "vitest";
import { CF_BEACON_SRC, addCfBeacon } from "../src/cf-analytics";

function fakeDoc() {
  const added: Record<string, string>[] = [];
  return {
    added,
    createElement: () => {
      const el: Record<string, string> & { setAttribute(k: string, v: string): void } = {
        setAttribute(k: string, v: string) { el[k] = v; },
      } as never;
      return el as unknown as HTMLScriptElement;
    },
    head: { appendChild: (n: unknown) => added.push(n as Record<string, string>) },
    querySelector: (sel: string) => added.find((a) => sel === `script[src="${a.src}"]`) ?? null,
  };
}

describe("addCfBeacon (L7 Cloudflare Web Analytics)", () => {
  it("adds one module script with the token as data-cf-beacon", () => {
    const doc = fakeDoc();
    expect(addCfBeacon(doc, " tok123 ")).toBe(true);
    expect(doc.added).toHaveLength(1);
    expect(doc.added[0]).toMatchObject({ type: "module", src: CF_BEACON_SRC, "data-cf-beacon": '{"token":"tok123"}' });
    expect(addCfBeacon(doc, "tok123")).toBe(false); // 한 화면에 하나만
    expect(doc.added).toHaveLength(1);
  });

  it("adds nothing when the token is empty", () => {
    const doc = fakeDoc();
    expect(addCfBeacon(doc, "")).toBe(false);
    expect(addCfBeacon(doc, undefined)).toBe(false);
    expect(doc.added).toHaveLength(0);
  });
});
