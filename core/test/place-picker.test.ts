import { beforeEach, describe, expect, it, vi } from "vitest";

// 구글 Maps JS·Places(New)를 흉내 낸다: 실제 구글 호출 없음
const calls: { name: string; arg?: any }[] = [];
const handlers: Record<string, (e: any) => void> = {};
let suggestionsResult: any[] = [];
let failSearch = false;
let detail: { displayName: string | null; location: { lat: () => number; lng: () => number } | null; id: string } = {
  displayName: "도톤보리", location: { lat: () => 34.6687, lng: () => 135.5013 }, id: "ChIJabc",
};
vi.mock("@googlemaps/js-api-loader", () => ({
  setOptions: (o: object) => calls.push({ name: "setOptions", arg: o }),
  importLibrary: async (name: string) => ({
    maps: {
      Map: class {
        constructor(_el: unknown, public o: any) { calls.push({ name: "map", arg: o }); }
        addListener(e: string, f: (x: any) => void) { handlers[e] = f; }
        panTo(p: any) { calls.push({ name: "panTo", arg: p }); }
        setZoom(z: number) { calls.push({ name: "setZoom", arg: z }); }
        setCenter(c: any) { calls.push({ name: "setCenter", arg: c }); }
      },
    },
    marker: { AdvancedMarkerElement: class { constructor(public o: any) { calls.push({ name: "marker", arg: o }); } } },
    places: {
      AutocompleteSessionToken: class { constructor() { calls.push({ name: "token" }); } },
      AutocompleteSuggestion: {
        fetchAutocompleteSuggestions: async (req: any) => {
          calls.push({ name: "autocomplete", arg: req });
          if (failSearch) throw new Error("boom");
          return { suggestions: suggestionsResult };
        },
      },
      Place: class {
        displayName: string | null = null; location: unknown = null; id = "";
        constructor(public o: any) { calls.push({ name: "place", arg: o }); }
        async fetchFields(f: any) { calls.push({ name: "fetchFields", arg: f }); Object.assign(this, detail); }
      },
    },
  })[name as "maps"],
}));
const { createPlacePicker } = await import("../src/place-picker");

const sug = (main: string, secondary: string, place = {}) => ({
  placePrediction: { mainText: { text: main }, secondaryText: { text: secondary }, text: { text: `${main} ${secondary}` }, toPlace: () => ({ ...detail, fetchFields: async (f: any) => { calls.push({ name: "fetchFields", arg: f }); } }), ...place },
});
const make = () => createPlacePicker({} as HTMLElement, {
  apiKey: "k", mapId: "pick-map", center: { lat: 34.67, lng: 135.5 }, zoom: 12, onPlaceClick: (load) => clicks.push(load),
});
let clicks: (() => Promise<unknown>)[];

beforeEach(() => {
  calls.length = 0; clicks = []; failSearch = false; suggestionsResult = [];
  detail = { displayName: "도톤보리", location: { lat: () => 34.6687, lng: () => 135.5013 }, id: "ChIJabc" };
});

describe("createPlacePicker (구글 가짜)", () => {
  it("지도는 별도 Map ID로 만들고 POI 아이콘을 누를 수 있게 둔다", async () => {
    await make();
    const m = calls.find((c) => c.name === "map")!.arg;
    expect(m).toMatchObject({ mapId: "pick-map", zoom: 12, center: { lat: 34.67, lng: 135.5 }, streetViewControl: false });
  });

  it("search: 한국어로 요청하고 도시 중심 주변을 우선하되 지역은 제한하지 않는다", async () => {
    suggestionsResult = [sug("도톤보리", "오사카")];
    const p = await make();
    const r = await p.search("도톤");
    expect(r.map((s) => [s.main, s.secondary])).toEqual([["도톤보리", "오사카"]]);
    const req = calls.find((c) => c.name === "autocomplete")!.arg;
    expect(req).toMatchObject({ input: "도톤", language: "ko" });
    expect(req.locationBias).toBeTruthy();
    expect(req).not.toHaveProperty("locationRestriction");
    expect(req).not.toHaveProperty("includedRegionCodes");
  });

  it("search 실패는 그대로 던진다(화면이 ⑥ 상태로)", async () => {
    failSearch = true;
    const p = await make();
    await expect(p.search("x")).rejects.toThrow("boom");
  });

  it("제안을 고르면 이름·좌표·구글 번호를 돌려주고 지도가 그곳으로 가며 핀이 꽂힌다", async () => {
    suggestionsResult = [sug("도톤보리", "오사카")];
    const p = await make();
    const [s] = await p.search("도톤");
    const picked = await s.pick();
    expect(picked).toEqual({ name: "도톤보리", lat: 34.6687, lng: 135.5013, google_place_id: "ChIJabc" });
    expect(calls.find((c) => c.name === "fetchFields")!.arg.fields).toEqual(expect.arrayContaining(["displayName", "location", "id"]));
  });

  it("show는 핀과 이동·확대, clearPin은 핀을 지운다", async () => {
    const p = await make();
    p.show({ lat: 1, lng: 2 });
    expect(calls.some((c) => c.name === "marker" && c.arg.position.lat === 1)).toBe(true);
    expect(calls.some((c) => c.name === "panTo")).toBe(true);
    p.clearPin();
  });

  it("지도의 장소 아이콘을 누르면 기본 정보창을 막고(stop) 정보를 불러오는 함수를 넘긴다", async () => {
    await make();
    const stop = vi.fn();
    handlers.click({ placeId: "ChIJpoi", stop, latLng: { lat: () => 1, lng: () => 2 } });
    expect(stop).toHaveBeenCalled();
    expect(clicks).toHaveLength(1);
    const picked = await clicks[0]();
    expect(calls.find((c) => c.name === "place")!.arg).toMatchObject({ id: "ChIJpoi", requestedLanguage: "ko" });
    expect(picked).toMatchObject({ name: "도톤보리", google_place_id: "ChIJabc" });
  });

  it("빈 곳(placeId 없음)을 누르면 아무 일 없다", async () => {
    await make();
    handlers.click({ stop: vi.fn() });
    expect(clicks).toHaveLength(0);
  });

  it("이름이나 좌표가 없는 장소는 던진다(⑧ 정보 실패)", async () => {
    await make();
    handlers.click({ placeId: "x", stop: vi.fn() });
    detail = { displayName: null, location: null, id: "x" };
    await expect(clicks[0]()).rejects.toThrow();
  });
});

describe("gm_authFailure 공유(결과 지도와 지도 고르기 창이 서로 덮어쓰지 않음)", () => {
  it("두 곳이 등록한 처리기가 모두 불린다", async () => {
    vi.stubGlobal("window", {});
    const { onGoogleAuthFailure } = await import("../src/google-loader");
    const a = vi.fn(), b = vi.fn();
    onGoogleAuthFailure(a);
    onGoogleAuthFailure(b);
    (window as unknown as { gm_authFailure: () => void }).gm_authFailure();
    expect(a).toHaveBeenCalledTimes(1);
    expect(b).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });
});
