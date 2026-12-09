import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { REVEAL_INTERVAL_MS, createReveal } from "../src/reveal";

describe("createReveal (D-075 places appear one by one)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("shows the first place at once, then one more per interval", () => {
    const seen: number[] = [];
    const r = createReveal((n) => seen.push(n));
    r.update(3);
    expect(seen).toEqual([1]);
    vi.advanceTimersByTime(REVEAL_INTERVAL_MS - 1);
    expect(seen).toEqual([1]);
    vi.advanceTimersByTime(1);
    expect(seen).toEqual([1, 2]);
    vi.advanceTimersByTime(REVEAL_INTERVAL_MS * 5);
    expect(seen).toEqual([1, 2, 3]);
  });

  it("keeps the spacing when places keep arriving during the reveal", () => {
    const seen: number[] = [];
    const r = createReveal((n) => seen.push(n));
    r.update(1);
    r.update(2);
    r.update(3);
    expect(seen).toEqual([1]);
    vi.advanceTimersByTime(REVEAL_INTERVAL_MS);
    expect(seen).toEqual([1, 2]);
  });

  it("flush (done, error or reduced motion) shows the rest at once and stops the timer", () => {
    const seen: number[] = [];
    const r = createReveal((n) => seen.push(n));
    r.update(5);
    r.update(5, true);
    expect(seen).toEqual([1, 5]);
    vi.advanceTimersByTime(REVEAL_INTERVAL_MS * 10);
    expect(seen).toEqual([1, 5]);
  });

  it("interval 0 (reduced motion) shows everything at once", () => {
    const seen: number[] = [];
    createReveal((n) => seen.push(n), 0).update(4);
    expect(seen).toEqual([4]);
  });

  it("a smaller total (new request) resets the count", () => {
    const seen: number[] = [];
    const r = createReveal((n) => seen.push(n));
    r.update(3, true);
    r.update(0);
    expect(seen).toEqual([3, 0]);
    r.update(2);
    expect(seen).toEqual([3, 0, 1]);
  });
});
