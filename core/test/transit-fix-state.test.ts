import { describe, expect, it } from "vitest";
import type { Leg, Place, RouteEvent } from "../src/contract";
import { initialRouteState, reduceRoute } from "../src/route-state";
import { legPaths } from "../src/timeline";
import { applyReplace } from "../src/replace";
import type { Correction } from "../src/transit-correction";
import {
  bannerOf, correctionFor, dismissBanner, emptyFix, estimatedLegs, isCorrected, pendingLegs, reconcileFix, removeCorrection, setCorrection,
} from "../src/transit-fix-state";

const place = (id: string, lat = 34.67, lng = 135.5): Place => ({
  type: "place", id, name_ko: id, name_local: id, theme: "sight", lat, lng, badges: [], price_band: null, closed_unknown: false, google_place_id: null,
});
const walk = (from: string, to: string): Leg => ({ from, to, mode: "walk", minutes: 5, meters: 300, polyline: null, estimated: false, maps_url: null });
const tr = (from: string, to: string): Leg => ({ from, to, mode: "transit_est", minutes: 15, meters: 3000, polyline: null, estimated: true, maps_url: "u" });
const C = (m = 20): Correction => ({ kind: "transit", minutes: m, transfers: 0, route: "가 → 나", rows: [], fareText: null, attribution: null, meters: null });

const single = (recId: string, legs: Leg[], ids = ["a", "b", "c"]) => {
  const ev: RouteEvent[] = [{ type: "accepted", rec_id: recId }, ...ids.map((i) => place(i)), { type: "route", order: ids, legs }, { type: "done", rec_id: recId, fallback: false }];
  return ev.reduce(reduceRoute, initialRouteState());
};
const multi = (recId: string) => {
  const ev: RouteEvent[] = [
    { type: "accepted", rec_id: recId },
    { ...place("a"), day: 1 }, { ...place("b"), day: 1 }, { ...place("c"), day: 2 }, { ...place("d"), day: 2 },
    { type: "route", day: 1, order: ["a", "b"], legs: [tr("a", "b")] },
    { type: "route", day: 2, order: ["c", "d"], legs: [tr("c", "d")] },
    { type: "done", rec_id: recId, fallback: false, days: 2 },
  ];
  return ev.reduce(reduceRoute, initialRouteState());
};

describe("추정 구간 목록·개수", () => {
  it("대중교통 추정 구간만 센다(도보 추정·확정은 제외), 여러 날은 날 순서", () => {
    const s = single("r1", [walk("a", "b"), tr("b", "c")]);
    expect(estimatedLegs(s)).toEqual([{ day: null, leg: s.legs[1] }]);
    const m = multi("r2");
    expect(estimatedLegs(m).map((x) => `${x.day}:${x.leg.from}>${x.leg.to}`)).toEqual(["1:a>b", "2:c>d"]);
  });
  it("보정 확정 값을 넣으면 미보정 목록에서 빠지고 조회·삭제된다", () => {
    const s = single("r1", [tr("a", "b"), tr("b", "c")]);
    let f = reconcileFix(emptyFix(), s).fix;
    f = setCorrection(f, null, s.legs[0], C());
    expect(pendingLegs(s, f).map((x) => x.leg.to)).toEqual(["c"]);
    expect(correctionFor(f, null, s.legs[0])?.minutes).toBe(20);
    expect(isCorrected(f, null, s.legs[0])).toBe(true);
    expect(isCorrected(f, null, s.legs[1])).toBe(false);
    f = removeCorrection(f, null, s.legs[0]);
    expect(pendingLegs(s, f)).toHaveLength(2);
  });
});

describe("바꾸기·다시 추천 때 유지 규칙(5-1-8)", () => {
  it("새 추천(rec_id 변경)이면 전부 초기화, 배너 닫힘도 초기화", () => {
    const s1 = single("r1", [tr("a", "b"), tr("b", "c")]);
    let f = reconcileFix(emptyFix(), s1).fix;
    f = dismissBanner(setCorrection(f, null, s1.legs[0], C()));
    const r = reconcileFix(f, single("r2", [tr("a", "b"), tr("b", "c")]));
    expect(r.fix.recId).toBe("r2");
    expect(Object.keys(r.fix.items)).toEqual([]);
    expect(r.fix.dismissed).toBe(false);
    expect(r.dropped).toBe(0); // 새 추천이라 "사라졌어요" 알림은 없다
  });
  it("같은 추천에서 바꾸기: 같은 from→to만 유지, 나머지는 버리고 개수를 센다", () => {
    const s1 = single("r1", [tr("a", "b"), tr("b", "c")]);
    let f = reconcileFix(emptyFix(), s1).fix;
    f = setCorrection(setCorrection(f, null, s1.legs[0], C(11)), null, s1.legs[1], C(22));
    const s2 = single("r1", [tr("a", "b"), tr("b", "x")], ["a", "b", "x"]); // b→c가 b→x로 바뀜
    const r = reconcileFix(f, s2);
    expect(r.dropped).toBe(1);
    expect(correctionFor(r.fix, null, s2.legs[0])?.minutes).toBe(11);
    expect(correctionFor(r.fix, null, s2.legs[1])).toBeNull();
    expect(pendingLegs(s2, r.fix).map((x) => x.leg.to)).toEqual(["x"]);
  });
  it("여러 날: 다른 날 보정은 영향 없다", () => {
    const m = multi("r1");
    let f = reconcileFix(emptyFix(), m).fix;
    f = setCorrection(setCorrection(f, 1, m.dayRoutes[0].legs[0], C(1)), 2, m.dayRoutes[1].legs[0], C(2));
    // 1일차의 구간이 d1→? 로 달라짐: 2일차 보정만 남는다
    const m2 = applyReplace(m, { replaced_id: "b", place: { ...place("z"), day: 1 }, intro: { type: "intro", id: "z", text: "", basis: "template", attribution: null }, route: { order: ["a", "z"], legs: [tr("a", "z")], day: 1 } } as never, 1);
    const r = reconcileFix(f, m2);
    expect(r.dropped).toBe(1);
    expect(correctionFor(r.fix, 2, m2.dayRoutes[1].legs[0])?.minutes).toBe(2);
    expect(correctionFor(r.fix, 1, m2.dayRoutes[0].legs[0])).toBeNull();
  });
  it("버린 것도 바뀐 것도 없으면 같은 객체를 돌려준다(불필요한 화면 갱신 방지)", () => {
    const s1 = single("r1", [tr("a", "b")], ["a", "b"]);
    let f = reconcileFix(emptyFix(), s1).fix;
    expect(reconcileFix(f, s1).fix).toBe(f);
    f = setCorrection(f, null, s1.legs[0], C());
    expect(reconcileFix(f, s1).fix).toBe(f);
  });
  it("추천이 다 오기 전(phase≠done)에는 배너가 없다", () => {
    const s = { ...single("r1", [tr("a", "b")], ["a", "b"]), phase: "waiting" as const };
    expect(bannerOf(emptyFix(), s, true).kind).toBe("none");
    expect(bannerOf(emptyFix(), s, false).kind).toBe("none");
  });
  it("버려진 구간이 생기면 완료 문구 숨김이 풀려 배너가 다시 나온다", () => {
    const s1 = single("r1", [tr("a", "b")], ["a", "b"]);
    let f = reconcileFix(emptyFix(), s1).fix;
    f = setCorrection(f, null, s1.legs[0], C());
    expect(bannerOf(f, s1, true).kind).toBe("done");
    f = { ...f, doneHidden: true };
    expect(bannerOf(f, s1, true).kind).toBe("none");
    const s2 = single("r1", [tr("a", "q")], ["a", "q"]);
    const r = reconcileFix(f, s2);
    expect(r.fix.doneHidden).toBe(false);
    expect(bannerOf(r.fix, s2, true)).toMatchObject({ kind: "pending", n: 1 });
  });
});

describe("배너 상태", () => {
  const s = single("r1", [tr("a", "b"), tr("b", "c")]);
  it("추정 대중교통이 0개면 배너 없음", () => {
    expect(bannerOf(emptyFix(), single("r", [walk("a", "b")], ["a", "b"]), true).kind).toBe("none");
  });
  it("데스크톱: 남은 수 N, 모두 끝나면 완료(C), 터치: 안내 + 닫으면 같은 추천에서는 안 보임", () => {
    let f = reconcileFix(emptyFix(), s).fix;
    expect(bannerOf(f, s, true)).toMatchObject({ kind: "pending", n: 2, c: 0 });
    expect(bannerOf(f, s, false)).toMatchObject({ kind: "touch", n: 2 });
    f = dismissBanner(f);
    expect(bannerOf(f, s, false).kind).toBe("none");
    expect(bannerOf(f, s, true)).toMatchObject({ kind: "pending", n: 2 }); // 데스크톱 배너에는 닫기가 없다
    f = setCorrection(setCorrection(f, null, s.legs[0], C()), null, s.legs[1], C());
    expect(bannerOf(f, s, true)).toMatchObject({ kind: "done", n: 0, c: 2 });
  });
});

describe("legPaths: 보정한 구간은 estimated 해제 + corrected(파랑 점선)", () => {
  const places = [place("a", 34.1, 135.1), place("b", 34.2, 135.2)];
  it("함수를 안 넘기면 기존 동작 그대로", () => {
    const [p] = legPaths([tr("a", "b")], places, null);
    expect(p).toMatchObject({ dashed: true, estimated: true });
    expect(p.corrected).toBeUndefined();
  });
  it("보정 여부 함수가 참이면 점선은 그대로, estimated는 꺼지고 corrected가 켜진다", () => {
    const [p] = legPaths([tr("a", "b")], places, null, () => true);
    expect(p).toMatchObject({ dashed: true, estimated: false, corrected: true });
  });
});

import { WALK_COLOR, staticOverlay } from "../src/static-map";
describe("정적 지도 덧그림: 보정한 구간 선", () => {
  it("보정한 구간은 점선 그대로 파랑(WALK_COLOR), 아니면 색 지정 없음(추정 주황)", () => {
    const s = single("r1", [tr("a", "b"), tr("b", "c")]);
    const o = staticOverlay(s, null, undefined, (l) => l.to === "b");
    expect(o.lines.map((l) => [l.to, l.dashed, l.color])).toEqual([["b", true, WALK_COLOR], ["c", true, undefined]]);
    expect(staticOverlay(s, null).lines.every((l) => l.color === undefined)).toBe(true);
  });
});
