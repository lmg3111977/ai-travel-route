import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// 구글 지도 JS를 흉내 내 만든 객체를 기록한다(키 없이 showRoute가 무엇을 그리는지 확인)
const made: { kind: string; opts: Record<string, any> }[] = [];
class Fake {
  map: unknown; position: unknown; glyphText?: string;
  constructor(public kind: string, public opts: Record<string, any> = {}) {
    Object.assign(this, opts);
    made.push(this);
  }
  setMap(m: unknown) { this.map = m; }
  setOptions(o: object) { Object.assign(this.opts, o); }
}
// 가짜 지도: 시점(가운데·줌)을 들고 있고, idle()로 "지도가 멈춤"을 흉내 낸다
const cam = { lat: 0, lng: 0, zoom: 13 };
let idle = () => {};
const handlers: Record<string, () => void> = {};
const fits: unknown[] = [];
const moves: { center: { lat: number; lng: number }; zoom: number }[] = [];
vi.mock("@googlemaps/js-api-loader", () => ({
  setOptions: () => {},
  importLibrary: async (name: string) => ({
    maps: {
      Map: class extends Fake {
        constructor(_el: unknown, o: object) { super("map", o); }
        fitBounds(b: { pts: unknown[] }) { fits.push(b); Object.assign(cam, { lat: 1, lng: 1, zoom: 10 + b.pts.length }); } // 점이 많을수록(전체 보기) 다른 줌
        addListener(e: string, f: () => void) { handlers[e] = f; if (e === "idle") idle = f; }
        getCenter() { return { lat: () => cam.lat, lng: () => cam.lng }; }
        getZoom() { return cam.zoom; }
        panTo(p: { lat: number; lng: number }) { Object.assign(cam, p); }
        setZoom(z: number) { cam.zoom = z; }
        moveCamera(c: { center: { lat: number; lng: number }; zoom: number }) { moves.push(c); Object.assign(cam, { ...c.center, zoom: c.zoom }); }
      },
      Polyline: class extends Fake { constructor(o: object) { super("polyline", o); } },
    },
    marker: {
      AdvancedMarkerElement: class extends Fake {
        on: Record<string, () => void> = {};
        constructor(o: object) { super("marker", o); }
        addEventListener(e: string, f: () => void) { this.on[e] = f; }
      },
      PinElement: class extends Fake { constructor(o: object) { super("pin", o); } },
    },
    core: { LatLngBounds: class extends Fake { pts: unknown[] = []; constructor() { super("bounds"); } extend(p: unknown) { this.pts.push(p); } } },
  } as Record<string, unknown>)[name],
}));
vi.stubGlobal("window", {});
vi.stubGlobal("document", { createElement: () => ({ style: {}, textContent: "" }) });

const { createMapRenderer } = await import("../src/map-renderer");
const { fitCamera } = await import("../src/map-zoom");
const { color } = await import("../src/design-tokens");

const place = (id: string, lat: number) => ({
  type: "place" as const, id, name_ko: id, name_local: id, theme: "sight" as const, lat, lng: 135.5,
  badges: [], price_band: null, closed_unknown: false, google_place_id: null,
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

    const markers = made.filter((m) => m.kind === "marker").map((m) => m.opts.content as any);
    expect(markers.slice(0, 2).map((c) => c.textContent)).toEqual(["2", "1"]); // a는 2번째, b는 1번째
    const lines = made.filter((m) => m.kind === "polyline");
    expect(lines).toHaveLength(2);
    expect(lines[0].opts.strokeOpacity).toBeGreaterThan(0);
    expect(lines[1].opts.strokeOpacity).toBe(0);
    expect(lines[1].opts.icons).toHaveLength(1); // 점선 = 반복 아이콘
    const labels = made.filter((m) => m.kind === "marker" && (m.opts.content as any)?.textContent === "추정");
    expect(labels).toHaveLength(1);

    // V6 노선도형(D-048 ⑫): 장소 핀은 흰 원 + 파란 테두리·파란 번호, 출발은 검은 사각 "출발", 선 색은 토큰
    const stop = markers[0].style.cssText;
    expect(stop).toContain("border-radius:50%");
    expect(stop).toContain(`background:${color.bg}`);
    expect(stop).toContain(`border:3px solid ${color.route}`);
    expect(stop).toContain(`color:${color.route}`);
    const startEl = markers.find((c) => c.textContent === "출발");
    expect(startEl.style.cssText).toContain(`background:${color.ink}`);
    expect(startEl.style.cssText).toContain(`color:${color.onDark}`);
    expect(startEl.style.cssText).not.toContain("50%;");
    expect(lines[0].opts.strokeColor).toBe(color.route);
    expect(lines[1].opts.icons[0].icon.strokeColor).toBe(color.est);

    r.clear();
    expect(lines.every((l: any) => l.map === null)).toBe(true);
  });

  it("P4 출발 핀: 이름이 있으면 말풍선 '{이름} 출발', 없으면 '출발 지점', start null이면 핀 없음·범위는 장소·구간만", async () => {
    const r = await createMapRenderer({} as HTMLElement, { apiKey: "k", mapId: "m", center: { lat: 0, lng: 0 } });
    r.addPlace(place("a", 34.67));
    const start = { lat: 34.66, lng: 135.5 };
    const path = [{ to: "a", dashed: false, estimated: false, path: [start, { lat: 34.67, lng: 135.5 }] }];
    const titles = () => made.filter((m) => m.kind === "marker" && (m.opts.content as any)?.textContent === "출발").map((m) => m.opts.title);
    r.showRoute(path, ["a"], start, "우메다");
    expect(titles()).toEqual(["우메다 출발"]);
    r.showRoute(path, ["a"], start);
    expect(titles().at(-1)).toBe("출발 지점");
    made.length = 0;
    fits.length = 0;
    r.showRoute([{ to: "a", dashed: false, estimated: false, path: [{ lat: 34.67, lng: 135.5 }, { lat: 34.68, lng: 135.5 }] }], ["a"], null);
    expect(titles()).toEqual([]);
    expect((fits[0] as { pts: { lat: number }[] }).pts.some((p) => p.lat === 34.66)).toBe(false);
  });

  it("focus: a leg fades the other lines and fits that leg; a place pans there; null restores and goes home", async () => {
    const moved: boolean[] = [];
    const r = await createMapRenderer({} as HTMLElement, { apiKey: "k", mapId: "m", center: { lat: 0, lng: 0 }, onMoved: (m) => moved.push(m) });
    r.addPlace(place("a", 34.67));
    r.addPlace(place("b", 34.70));
    const start = { lat: 34.66, lng: 135.5 };
    const legB = [{ lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.5 }];
    r.showRoute([
      { to: "a", dashed: false, estimated: false, path: [start, { lat: 34.67, lng: 135.5 }] },
      { to: "b", dashed: true, estimated: false, path: legB },
    ], ["a", "b"], start);
    idle(); // 전체 보기에서 멈춤 → 기억
    expect(moved.at(-1)).toBe(false);
    const [walk, dash] = made.filter((m) => m.kind === "polyline") as any[];

    r.focus({ kind: "leg", to: "b" });
    expect(walk.opts.strokeOpacity).toBeLessThan(0.5);
    expect(dash.opts.icons[0].icon.strokeOpacity).toBe(1);
    expect((fits.at(-1) as any).pts).toEqual(legB);
    Object.assign(cam, { zoom: 19 }); idle(); // 테스트용 줌(전체 보기 줌과 다름)
    expect(moved.at(-1)).toBe(true); // 전체 보기에서 벗어남 → 위치 초기화 버튼

    r.focus({ kind: "leg", to: "a" });
    expect(walk.opts.strokeOpacity).toBe(0.85);
    expect(dash.opts.icons[0].icon.strokeOpacity).toBeLessThan(0.5);

    r.focus({ kind: "place", id: "b" });
    expect(walk.opts.strokeOpacity).toBe(0.85); // 장소는 선 색을 바꾸지 않는다
    expect(dash.opts.icons[0].icon.strokeOpacity).toBe(1);
    expect(cam).toMatchObject({ lat: 34.7, lng: 135.5 });
    expect(cam.zoom).toBeGreaterThanOrEqual(16);

    r.resetView();
    idle();
    expect(moved.at(-1)).toBe(false);
    r.focus(null);
    expect(walk.opts.strokeOpacity).toBe(0.85);
  });

  it("onPick: place pins are clickable(keyboard too, gmpClickable) and report the place id; the title says the visit number", async () => {
    const picked: string[] = [];
    const r = await createMapRenderer({} as HTMLElement, { apiKey: "k", mapId: "m", center: { lat: 0, lng: 0 }, onPick: (id) => picked.push(id) });
    r.addPlace(place("a", 34.67));
    r.addPlace(place("b", 34.70));
    const start = { lat: 34.66, lng: 135.5 };
    r.showRoute([{ to: "b", dashed: false, estimated: false, path: [start, { lat: 34.7, lng: 135.5 }] }], ["b", "a"], start);
    const [a, b] = made.filter((m) => m.kind === "marker") as any[];
    expect(a.opts.gmpClickable).toBe(true);
    expect(b.title).toBe("1번 b");
    expect(a.title).toBe("2번 a");
    b.on["gmp-click"]();
    expect(picked).toEqual(["b"]);
    const startPin = made.find((m) => m.kind === "marker" && m.opts.title === "출발 지점") as any;
    expect(startPin.opts.gmpClickable).toBeFalsy(); // 출발은 카드가 없어 누를 수 없음
    // 오른쪽 아래 지도 전환 버튼과 겹치는 스트리트뷰 버튼은 끈다(스트리트뷰는 따로 과금되는 기능이기도 함)
    expect(made.find((m) => m.kind === "map")!.opts.streetViewControl).toBe(false);
  });

  it("P5 showAll: 모든 날을 날짜 색 핀·선으로 그리고 핀 이름 '{d}일차 {n}번 {이름}', 누르면 장소 id와 일차를 넘긴다", async () => {
    const picked: [string, number | undefined][] = [];
    const r = await createMapRenderer({} as HTMLElement, { apiKey: "k", mapId: "m", center: { lat: 0, lng: 0 }, onPick: (id, day) => picked.push([id, day]) });
    const s1 = { lat: 34.66, lng: 135.5 }, s2 = { lat: 34.72, lng: 135.5 };
    r.showAll([
      { day: 1, color: color.route, places: [place("a", 34.67)], start: s1, startName: "난바",
        paths: [{ to: "a", dashed: false, estimated: false, path: [s1, { lat: 34.67, lng: 135.5 }] }] },
      { day: 2, color: color.day2, places: [place("b", 34.73), place("c", 34.74)], start: s2,
        paths: [{ to: "b", dashed: true, estimated: true, path: [s2, { lat: 34.73, lng: 135.5 }] }] },
    ]);
    const pins = made.filter((m) => m.kind === "marker" && m.opts.gmpClickable) as any[];
    expect(pins.map((p) => p.opts.title)).toEqual(["1일차 1번 a", "2일차 1번 b", "2일차 2번 c"]); // 날마다 ①부터
    expect(pins[1].opts.content.style.cssText).toContain(`border:3px solid ${color.day2}`);
    pins[1].on["gmp-click"]();
    expect(picked).toEqual([["b", 2]]);
    const lines = made.filter((m) => m.kind === "polyline") as any[];
    expect(lines[0].opts.strokeColor).toBe(color.route);
    expect(lines[1].opts.icons[0].icon.strokeColor).toBe(color.day2); // 추정 점선도 그날 색
    expect(made.some((m) => m.kind === "marker" && m.opts.title === "1일차 난바 출발")).toBe(true);
    r.clear();
    expect(pins.every((p) => p.map === null)).toBe(true);
  });

  it("does not take a hand-dragged view as home when the home fit never settled", async () => {
    const moved: boolean[] = [];
    const r = await createMapRenderer({} as HTMLElement, { apiKey: "k", mapId: "m", center: { lat: 0, lng: 0 }, onMoved: (m) => moved.push(m) });
    r.addPlace(place("a", 34.67));
    const start = { lat: 34.66, lng: 135.5 };
    r.showRoute([{ to: "a", dashed: false, estimated: false, path: [start, { lat: 34.67, lng: 135.5 }] }], ["a"], start);
    idle(); // 전체 보기 기억(lat 1, lng 1, zoom 14)
    r.resetView(); // 이미 전체 보기라 idle이 안 온다고 가정
    handlers.dragstart();
    Object.assign(cam, { lat: 5 }); idle();
    expect(moved.at(-1)).toBe(true);
  });

  it("a focus that arrives before the home view settles (opening the live map with a card selected) waits, so home stays the whole route", async () => {
    const moved: boolean[] = [];
    const r = await createMapRenderer({} as HTMLElement, { apiKey: "k", mapId: "m", center: { lat: 0, lng: 0 }, onMoved: (m) => moved.push(m) });
    r.addPlace(place("a", 34.67));
    r.addPlace(place("b", 34.70));
    const start = { lat: 34.66, lng: 135.5 };
    r.showRoute([
      { to: "a", dashed: false, estimated: false, path: [start, { lat: 34.67, lng: 135.5 }] },
      { to: "b", dashed: false, estimated: false, path: [{ lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.5 }] },
    ], ["a", "b"], start);
    const homeZoom = cam.zoom;
    r.focus({ kind: "leg", to: "b" }); // 전체 보기가 멈추기 전
    idle(); // 전체 보기 기억 → 미뤄 둔 강조 적용
    expect(cam.zoom).not.toBe(homeZoom);
    idle();
    expect(moved.at(-1)).toBe(true); // 강조 시점은 전체 보기가 아니다 → 버튼 보임
  });
});

describe("상세 지도 카드 이동 애니메이션(M4)", () => {
  const handlersOf: Record<string, () => void> = {};
  const FRAME = { clientWidth: 400, clientHeight: 300, addEventListener: (e: string, f: () => void) => { handlersOf[e] = f; } } as unknown as HTMLElement & { clientWidth: number };
  let t = 0;
  let pending: ((now: number) => void)[] = [];
  const tick = (ms: number) => { t += ms; const run = pending; pending = []; run.forEach((f) => f(t)); };
  async function setup(reduced = false) {
    moves.length = 0; pending = []; t = 0;
    (FRAME as any).clientWidth = 400; (FRAME as any).clientHeight = 300;
    vi.stubGlobal("requestAnimationFrame", (f: (n: number) => void) => pending.push(f));
    vi.stubGlobal("cancelAnimationFrame", () => { pending = []; });
    vi.stubGlobal("window", { matchMedia: () => ({ matches: reduced }) });
    const moved: boolean[] = [];
    const r = await createMapRenderer(FRAME, { apiKey: "k", mapId: "m", center: { lat: 0, lng: 0 }, onMoved: (m) => moved.push(m) });
    r.addPlace(place("a", 34.67));
    r.addPlace(place("b", 34.70));
    const start = { lat: 34.66, lng: 135.5 };
    r.showRoute([
      { to: "a", dashed: false, estimated: false, path: [start, { lat: 34.67, lng: 135.5 }] },
      { to: "b", dashed: false, estimated: false, path: [{ lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.5 }] },
    ], ["a", "b"], start);
    idle();
    return { r, moved };
  }
  afterEach(() => { vi.unstubAllGlobals(); vi.stubGlobal("window", {}); vi.stubGlobal("document", { createElement: () => ({ style: {}, textContent: "" }) }); });

  it("장소 카드: 순간이동 대신 800ms 동안 프레임마다 조금씩 옮기고, 끝에서 핀·줌 16에 닿는다", async () => {
    const { r } = await setup();
    Object.assign(cam, { lat: 34.66, lng: 135.5, zoom: 14 });
    r.focus({ kind: "place", id: "b" });
    expect(moves).toHaveLength(0); // 호출 즉시는 아직 안 움직임
    tick(1); tick(400);
    const mid = moves.at(-1)!;
    expect(mid.center.lat).toBeGreaterThan(34.66); expect(mid.center.lat).toBeLessThan(34.7);
    expect(mid.zoom).toBeGreaterThan(14); expect(mid.zoom).toBeLessThan(16);
    tick(400);
    expect(cam).toMatchObject({ lat: 34.7, lng: 135.5, zoom: 16 });
  });
  it("구간 카드·강조 해제도 같은 방식으로 움직이고, 움직이는 동안의 멈춤(idle)은 위치 초기화 버튼 상태를 바꾸지 않는다", async () => {
    const { r, moved } = await setup();
    const homeZoom = cam.zoom;
    r.focus({ kind: "leg", to: "b" });
    tick(1); tick(300);
    const n = moved.length;
    idle(); // 움직이는 중 멈춤 알림
    expect(moved).toHaveLength(n);
    tick(600);
    const legCam = fitCamera([{ lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.5 }], 400, 300, 80)!;
    expect(cam.lat).toBeCloseTo(legCam.lat, 9); expect(cam.lng).toBeCloseTo(legCam.lng, 9); expect(cam.zoom).toBeCloseTo(legCam.zoom, 9);
    idle();
    expect(moved.at(-1)).toBe(true);
    r.focus(null);
    tick(1); tick(900);
    const home = fitCamera([{ lat: 34.66, lng: 135.5 }, { lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.5 }], 400, 300, 48)!;
    expect(cam.zoom).toBeCloseTo(home.zoom, 9); // 지금 틀 크기로 다시 계산한 전체 보기
    expect(homeZoom).not.toBeCloseTo(home.zoom, 3);
    idle();
    expect(moved.at(-1)).toBe(false);
  });
  it("setInsetRight: 오른쪽이 패널에 가려진 폭만큼 구간 시점의 줌·가운데를 맞춘다(구글 지도는 가운데가 가려진 영역 가운데로)", async () => {
    const { r } = await setup();
    r.setInsetRight?.(150);
    r.focus({ kind: "leg", to: "b" });
    tick(1); tick(900);
    const want = fitCamera([{ lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.5 }], 400, 300, 80, 22, 150)!;
    expect(cam.zoom).toBeCloseTo(want.zoom, 9); expect(cam.lng).toBeCloseTo(want.lng, 9);
    const plain = fitCamera([{ lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.5 }], 400, 300, 80)!;
    expect(cam.lng).toBeGreaterThan(plain.lng); // 가운데가 오른쪽으로(구간은 왼쪽으로)
    r.setInsetRight?.(0);
  });
  it("손으로 끌기 시작하면 움직임을 멈추고, 움직이는 중 다시 누르면 지금 위치에서 새 목표로 이어 간다", async () => {
    const { r } = await setup();
    Object.assign(cam, { lat: 34.66, lng: 135.5, zoom: 14 });
    r.focus({ kind: "place", id: "b" });
    tick(1); tick(200);
    const here = { ...cam };
    handlers.dragstart();
    tick(800);
    expect(cam).toMatchObject(here); // 멈춤
    r.focus({ kind: "place", id: "a" });
    tick(1);
    expect(moves.at(-1)!.center.lat).toBeCloseTo(here.lat, 3); // 첫 프레임은 지금 위치에서 시작
    tick(800);
    expect(cam.lat).toBeCloseTo(34.67, 5);
  });
  it("움직이는 중 새 루트를 그리면 옛 움직임은 멈추고, 새 전체 보기가 확정되기 전 [위치 초기화]는 옛 시점으로 날아가지 않는다", async () => {
    const { r } = await setup();
    r.focus({ kind: "place", id: "b" });
    tick(1); tick(100);
    const n = moves.length;
    r.showRoute([{ to: "a", dashed: false, estimated: false, path: [{ lat: 34.66, lng: 135.5 }, { lat: 34.67, lng: 135.5 }] }], ["a"], null);
    tick(800);
    expect(moves).toHaveLength(n); // 옛 움직임이 새 fitBounds를 덮지 않는다
    moves.length = 0;
    r.resetView(); // 새 전체 보기가 아직 멈추기 전(capture 대기)
    tick(1); tick(800);
    expect(moves).toHaveLength(0); // 옛 homeCam으로 날아가지 않는다
  });
  it("전체 보기로 돌아간 뒤 지도가 줌을 부동소수 오차만큼 달리 보고해도 [위치 초기화]가 다시 숨는다", async () => {
    const { r, moved } = await setup();
    r.focus({ kind: "place", id: "b" });
    tick(1); tick(900); idle();
    expect(moved.at(-1)).toBe(true);
    r.focus(null);
    tick(1); tick(900);
    cam.zoom += 1e-9;
    idle();
    expect(moved.at(-1)).toBe(false);
  });
  it("휠·키보드·터치로 만지면 움직임이 멈춘다", async () => {
    for (const ev of ["wheel", "keydown", "pointerdown", "dblclick", "touchstart"]) {
      const { r } = await setup();
      Object.assign(cam, { lat: 34.66, lng: 135.5, zoom: 14 });
      r.focus({ kind: "place", id: "b" });
      tick(1); tick(200);
      const here = { ...cam };
      handlersOf[ev]();
      tick(800);
      expect(cam).toMatchObject(here);
    }
  });
  it("창 크기가 바뀐 뒤 전체 보기·[위치 초기화]는 옛 시점이 아니라 지금 틀 크기로 다시 계산한 시점으로 간다", async () => {
    const { r } = await setup();
    r.focus({ kind: "place", id: "b" });
    tick(1); tick(900); idle();
    (FRAME as any).clientWidth = 200; (FRAME as any).clientHeight = 500;
    r.resetView();
    tick(1); tick(900);
    const want = fitCamera([{ lat: 34.66, lng: 135.5 }, { lat: 34.67, lng: 135.5 }, { lat: 34.7, lng: 135.5 }], 200, 500, 48)!;
    expect(cam.zoom).toBeCloseTo(want.zoom, 9);
  });
  it("prefers-reduced-motion이면 움직임 없이 바로 그 위치", async () => {
    const { r } = await setup(true);
    r.focus({ kind: "place", id: "b" });
    expect(cam).toMatchObject({ lat: 34.7, lng: 135.5 });
    expect(cam.zoom).toBeGreaterThanOrEqual(16);
    expect(pending).toHaveLength(0);
  });
});
