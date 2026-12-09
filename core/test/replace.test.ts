import { describe, expect, it } from "vitest";
import { addSeen, applyReplace, loadSeen, replaceErrorText, replaceRoute, saveSeen, SEEN_MAX } from "../src/replace";
import { initialRouteState, reduceRoute } from "../src/route-state";
import { HttpError } from "../src/sse-client";
import type { Place, ReplaceResponse, RouteEvent } from "../src/contract";

const place = (id: string, theme: Place["theme"] = "sight"): Place => ({
  type: "place", id, name_ko: id, name_local: id, theme, lat: 34.6, lng: 135.5,
  badges: [], price_band: null, closed_unknown: false, google_place_id: null,
});
const leg = (from: string, to: string) => ({
  from, to, mode: "walk" as const, minutes: 5, meters: 300, polyline: null, estimated: true, maps_url: null,
});
const intro = (id: string): RouteEvent => ({ type: "intro", id, text: id, basis: "template", attribution: null });

describe("seen ids (R2a 다시 추천)", () => {
  it("adds new ids once and keeps only the latest SEEN_MAX", () => {
    expect(addSeen(["pl_a"], ["pl_a", "pl_b"])).toEqual(["pl_a", "pl_b"]);
    const many = Array.from({ length: SEEN_MAX + 5 }, (_, i) => `pl_${i}`);
    const kept = addSeen([], many);
    expect(kept).toHaveLength(SEEN_MAX);
    expect(kept[kept.length - 1]).toBe(`pl_${SEEN_MAX + 4}`);
    expect(kept[0]).toBe("pl_5");
  });

  it("re-seen ids move to the newest end so they are kept longest", () => {
    expect(addSeen(["pl_a", "pl_b"], ["pl_a"])).toEqual(["pl_b", "pl_a"]);
  });

  it("round-trips through storage and ignores broken values", () => {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    saveSeen(storage, ["pl_a", "pl_b"]);
    expect(loadSeen(storage)).toEqual(["pl_a", "pl_b"]);
    store.set([...store.keys()][0], "not json");
    expect(loadSeen(storage)).toEqual([]);
    store.set([...store.keys()][0], JSON.stringify([1, "pl_ok", "bad id"]));
    expect(loadSeen(storage)).toEqual(["pl_ok"]);
    expect(loadSeen(undefined)).toEqual([]);
  });
});

describe("applyReplace (R2b 바꾸기)", () => {
  const before = [
    { type: "accepted", rec_id: "r1" }, place("a"), place("b", "food"), place("c"),
    { type: "route", order: ["a", "b", "c"], legs: [leg("start", "a"), leg("a", "b"), leg("b", "c")] },
    intro("a"), intro("b"), intro("c"), { type: "done", rec_id: "r1", fallback: false },
  ] as RouteEvent[];
  const s = before.reduce(reduceRoute, initialRouteState());
  const resp: ReplaceResponse = {
    rec_id: "r1", replaced_id: "b", place: place("d", "food"),
    intro: { type: "intro", id: "d", text: "새 곳", basis: "template", attribution: null },
    route: { type: "route", order: ["d", "a", "c"], legs: [leg("start", "d"), leg("d", "a"), leg("a", "c")] },
  };

  it("swaps the place, reorders by the new route and replaces legs/intros", () => {
    const next = applyReplace(s, resp);
    expect(next.places.map((p) => p.id)).toEqual(["d", "a", "c"]);
    expect(next.legs.map((l) => l.to)).toEqual(["d", "a", "c"]);
    expect(next).not.toHaveProperty("timeline");
    expect(next.intros.d.text).toBe("새 곳");
    expect(next.intros.b).toBeUndefined();
    expect(next.phase).toBe("done");
    expect(next.recId).toBe("r1");
    expect(s.places.map((p) => p.id)).toEqual(["a", "b", "c"]); // 이전 상태는 그대로
  });
});

describe("applyReplace P4 (start · 휴무 띠)", () => {
  const sp = { code: "umeda", name_ko: "우메다", lat: 34.7025, lng: 135.4959 };
  const s0 = [{ type: "accepted", rec_id: "r1" }, place("a"), place("b"),
    { type: "route", order: ["a", "b"], legs: [leg("start", "a"), leg("a", "b")], start: sp },
    { type: "done", rec_id: "r1", fallback: false,
      must_visit_closed: [{ id: "a", name_ko: "a", weekday: 7 }, { id: "b", name_ko: "b", weekday: 2 }] }] as RouteEvent[];
  const s = s0.reduce(reduceRoute, initialRouteState());
  const resp = (route: Partial<ReplaceResponse["route"]>, replaced_id = "a"): ReplaceResponse => ({
    rec_id: "r1", replaced_id, place: place("d"), intro: { type: "intro", id: "d", text: "d", basis: "template", attribution: null },
    route: { type: "route", order: ["d", "b"], legs: [leg("start", "d"), leg("d", "b")], ...route },
  });

  it("바꾼 장소가 휴무였으면 그 줄만 띠에서 지운다(다른 휴무는 남음)", () => {
    expect(applyReplace(s, resp({})).mustVisitClosed).toEqual([{ id: "b", name_ko: "b", weekday: 2 }]);
  });
  it("휴무가 아닌 장소를 바꾸면 띠는 그대로, 마지막 휴무를 바꾸면 비어 띠가 사라진다", () => {
    const one = { ...s, mustVisitClosed: [{ id: "b", name_ko: "b", weekday: 2 }] };
    expect(applyReplace(one, resp({}, "a")).mustVisitClosed).toHaveLength(1);
    expect(applyReplace(one, resp({ order: ["a", "d"] }, "b")).mustVisitClosed).toEqual([]);
  });
  it("응답에 start가 없으면 지금 출발점을 유지하고, 있으면 따르고, null이면 지운다", () => {
    expect(applyReplace(s, resp({})).start).toEqual(sp);
    const other = { code: "namba", name_ko: "난바", lat: 1, lng: 2 };
    expect(applyReplace(s, resp({ start: other })).start).toEqual(other);
    expect(applyReplace(s, resp({ start: null })).start).toBeNull();
  });
});

describe("replaceRoute", () => {
  it("posts JSON to /api/routes/replace and returns the body", async () => {
    let seen: { url: string; init: RequestInit } | undefined;
    const fake = (async (url: string, init: RequestInit) => {
      seen = { url, init };
      return new Response(JSON.stringify({ rec_id: "r1" }), { status: 200 });
    }) as unknown as typeof fetch;
    const body = { rec_id: "r1", replace_id: "pl_b", kept_ids: ["pl_a", "pl_b"], exclude_ids: [] };
    const out = await replaceRoute("http://x/", body, { fetch: fake });
    expect(out.rec_id).toBe("r1");
    expect(seen!.url).toBe("http://x/api/routes/replace");
    expect(JSON.parse(seen!.init.body as string)).toEqual(body);
  });

  it("throws HttpError with the error body on refusal", async () => {
    const fake = (async () => new Response('{"type":"error","code":"NOT_ENOUGH_CANDIDATES","hint":"h"}',
      { status: 409 })) as unknown as typeof fetch;
    await expect(replaceRoute("http://x", { rec_id: "r", replace_id: "pl_a", kept_ids: ["pl_a"], exclude_ids: [] },
      { fetch: fake })).rejects.toBeInstanceOf(HttpError);
  });
});

describe("replaceErrorText", () => {
  const err = (status: number, code: string) => new HttpError(status, JSON.stringify({ type: "error", code, hint: "" }));
  it("explains each refusal in Korean", () => {
    expect(replaceErrorText(err(409, "NOT_ENOUGH_CANDIDATES"))).toContain("바꿀 곳이 더 없어요");
    expect(replaceErrorText(err(404, "REC_NOT_FOUND"))).toContain("다시 추천");
    expect(replaceErrorText(err(429, "RATE_LIMITED"))).toBe("잠깐 사이에 너무 많이 바꿨어요. 한 시간쯤 뒤에 다시 시도해 주세요.");
    expect(replaceErrorText(new HttpError(500, "oops"))).toContain("잠시 뒤");
    expect(replaceErrorText(new Error("net"))).toContain("잠시 뒤");
  });
  it("shows only the server hint for a replace-only daily cap (no 'whole service full' title)", () => {
    const hint = "오늘은 다른 곳으로 바꾸기를 더 쓸 수 없습니다. 다시 추천은 쓸 수 있습니다";
    const e = new HttpError(429, JSON.stringify({ type: "error", code: "DAILY_CAP", hint, cap: "google" }));
    expect(replaceErrorText(e)).toBe(hint);
  });
});
