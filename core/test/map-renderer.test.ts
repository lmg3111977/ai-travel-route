import { beforeEach, describe, expect, it, vi } from "vitest";

// 구글 지도 JS를 흉내 내 만든 객체를 기록한다(키 없이 showRoute가 무엇을 그리는지 확인)
const made: { kind: string; opts: Record<string, any> }[] = [];
class Fake {
  map: unknown; position: unknown; glyphText?: string;
  constructor(public kind: string, public opts: Record<string, any> = {}) {
    Object.assign(this, opts);
    made.push(this);
  }
  setMap(m: unknown) { this.map = m; }
}
vi.mock("@googlemaps/js-api-loader", () => ({
  setOptions: () => {},
  importLibrary: async (name: string) => ({
    maps: {
      Map: class extends Fake { constructor(_el: unknown, o: object) { super("map", o); } fitBounds() {} },
      Polyline: class extends Fake { constructor(o: object) { super("polyline", o); } },
    },
    marker: {
      AdvancedMarkerElement: class extends Fake { constructor(o: object) { super("marker", o); } },
      PinElement: class extends Fake { constructor(o: object) { super("pin", o); } },
    },
    core: { LatLngBounds: class extends Fake { constructor() { super("bounds"); } extend() {} } },
  } as Record<string, unknown>)[name],
}));
vi.stubGlobal("window", {});
vi.stubGlobal("document", { createElement: () => ({ style: {}, textContent: "" }) });

const { createMapRenderer } = await import("../src/map-renderer");

const place = (id: string, lat: number) => ({
  type: "place" as const, id, name_ko: id, name_local: id, theme: "sight" as const, lat, lng: 135.5,
  badges: [], stay_min: 60, price_band: null, closed_unknown: false, google_place_id: null,
});

describe("map renderer showRoute", () => {
  beforeEach(() => { made.length = 0; });

  it("renumbers pins by visit order, draws walk solid and transit dashed with an estimate label", async () => {
    const r = await createMapRenderer({} as HTMLElement, { apiKey: "k", mapId: "m", center: { lat: 0, lng: 0 } });
    r.addPlace(place("a", 34.67));
    r.addPlace(place("b", 34.70));
    const start = { lat: 34.66, lng: 135.5 };
    r.showRoute([
      { to: "b", dashed: false, estimated: false, path: [start, { lat: 34.7, lng: 135.5 }] },
      { to: "a", dashed: true, estimated: true, path: [{ lat: 34.7, lng: 135.5 }, { lat: 34.67, lng: 135.5 }] },
    ], ["b", "a"], start);

    const pins = made.filter((m) => m.kind === "pin");
    expect(pins.slice(0, 2).map((p: any) => p.glyphText)).toEqual(["2", "1"]); // a는 2번째, b는 1번째
    const lines = made.filter((m) => m.kind === "polyline");
    expect(lines).toHaveLength(2);
    expect(lines[0].opts.strokeOpacity).toBeGreaterThan(0);
    expect(lines[1].opts.strokeOpacity).toBe(0);
    expect(lines[1].opts.icons).toHaveLength(1); // 점선 = 반복 아이콘
    const labels = made.filter((m) => m.kind === "marker" && (m.opts.content as any)?.textContent === "추정");
    expect(labels).toHaveLength(1);

    r.clear();
    expect(lines.every((l: any) => l.map === null)).toBe(true);
  });
});
