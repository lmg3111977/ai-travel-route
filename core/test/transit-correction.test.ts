import { describe, expect, it } from "vitest";
import { parseTransitText } from "../src/transit-correction";

// D-025: 시험 글은 모두 형식만 흉내 낸 가짜 글이다(장소·역·노선·숫자 전부 지어낸 값). 실제 복사본은 쓰지 않는다.
const I = "\uE000"; // 아이콘 글자만 있는 줄(사설 영역 글자)
const join = (...l: string[]) => l.join("\n");

const EX1 = join(
  "저장됨", "최근 항목", "가상 카페 (예시)", "오후 3:05 - 오후 3:44(39분)", "가상선 > 샘플선", "¥420 39분",
  "출발: 가나역 〒000-0001 가상현 가상시 가나구 1-1", "도착: 마바공원 〒000-0002 가상현 가상시 마바구 2-2",
  "오후 3:08", "가나역", "승강장 3", "가상선 쾌속", "12분", "(정류장/역 4개)",
  "오후 3:20", "다라역", "승강장 2", "도보", "약 4분, 250 m",
  "오후 3:24", "다라남역", "샘플선 보통", "15분", "(정류장/역 6개)",
  "오후 3:41", "마바역", "도보", "약 3분, 0.2 km",
  "오후 3:44", "마바공원", "요금: AB¥420", "· 정거장 Gana: A01", "가상데이터 - 대중교통 데이터 생산자",
);
const EX2 = join(
  "오후 1:10 - 오후 1:31(21분)", "샘플선", "¥280 21분", "출발: 가나역", I, "〒000-0001 가상현 가상시 가나구 1-1",
  "도착: 다라공원", I, "〒000-0002 가상현 가상시 다라구 2-2",
  "오후 1:13", "가나역", "승강장 5", "SL 샘플선", "18분", "(정류장/역 7개)", "오후 1:31", "다라역",
);
const EX3 = join(
  "출발: 가나역 〒000-0001 가상현 가상시 가나구 1-1", "도착: 다라타워 〒000-0004 가상현 가상시 다라구 4-4",
  "오후 8:02", "도보", "약 2분", "오후 8:04", "가나역", "Loop 가상순환선 쾌속", "9분", "(가상순환선)", "오후 8:13", "다라역",
);
const EX4 = join(
  "오후 5:30 - 오후 6:02(32분)", "가상선",
  "출발: 가나역 〒000-0001 가상현 가상시 가나구 1-1", "도착: 마바역 〒000-0003 가상현 가상시 마바구 3-3",
  "오후 5:34", "가나역", "승강장 1", "차내 와이파이", "가상선 쾌속", "13분", "(정류장/역 5개)",
  "오후 5:47", "다라역", I, "승강장 2", "승강장 변경 및 혼잡 안내", "혼잡도 낮음", "도보", "약 12분, 1.2 km", "",
  "오후 5:59", "마바역", "요금: AB¥1,240", "열차 지연 가능성 안내", "· 정거장 Gana: A01", "가상데이터 - 대중교통 데이터 생산자",
);
const EX5 = join("최근 검색 가상 호텔", "출발: 가나역", "도착: 다라공원", "오후 2:00", "도보", "약 9분, 620 m");
const EX6 = join("저장됨", "최근 항목", "가상 카페 (예시)", "Leave at 10:05", "Platform 3");

const ride = (board: [string, string | null], line: string, service: string | null, minutes: number, stops: number | null, alight: [string, string | null] | null) => ({
  kind: "ride", board: { station: board[0], platform: board[1] }, line, service, headsign: null, minutes, stops,
  alight: alight ? { station: alight[0], platform: alight[1] } : null,
});

describe("parseTransitText — 결과.md 5-1-11 예시", () => {
  it("예 1: 환승 1회(승강장 있는 역·없는 역, 머리 요약 총 39분, 요금, 출처)", () => {
    expect(parseTransitText(EX1)).toEqual({
      ok: true, totalMinutes: 39, transfers: 1, fare: 420, attribution: "가상데이터 - 대중교통 데이터 생산자", unread: [],
      segments: [
        ride(["가나역", "3번"], "가상선", "쾌속", 12, 4, ["다라역", "2번"]),
        { kind: "walk", minutes: 4, meters: 250 },
        ride(["다라남역", null], "샘플선", "보통", 15, 6, ["마바역", null]),
        { kind: "walk", minutes: 3, meters: 200 },
      ],
    });
  });
  it("예 2: 직통, 아이콘·주소가 여러 줄, 요금은 `¥280 21분` 줄에서, 영문 조각 SL은 버림", () => {
    expect(parseTransitText(EX2)).toEqual({
      ok: true, totalMinutes: 21, transfers: 0, fare: 280, attribution: null, unread: [],
      segments: [ride(["가나역", "5번"], "샘플선", null, 18, 7, ["다라역", null])],
    });
  });
  it("예 3: `({이름})` 정거장 수는 null, 총 시간은 분의 합, 도보 거리 없음, 영문 조각 Loop 버림", () => {
    expect(parseTransitText(EX3)).toEqual({
      ok: true, totalMinutes: 11, transfers: 0, fare: null, attribution: null, unread: [],
      segments: [{ kind: "walk", minutes: 2, meters: null }, ride(["가나역", null], "가상순환선", "쾌속", 9, null, ["다라역", null])],
    });
  });
  it("예 4: 무시하는 줄과 못 읽은 줄(원래 자리 after), 요금 쉼표", () => {
    expect(parseTransitText(EX4)).toEqual({
      ok: true, totalMinutes: 32, transfers: 0, fare: 1240, attribution: "가상데이터 - 대중교통 데이터 생산자",
      segments: [ride(["가나역", "1번"], "가상선", "쾌속", 13, 5, ["다라역", "2번"]), { kind: "walk", minutes: 12, meters: 1200 }],
      unread: [{ after: 0, text: "차내 와이파이" }, { after: 1, text: "혼잡도 낮음" }, { after: 2, text: "열차 지연 가능성 안내" }],
    });
  });
  it("예 5: 도보만", () => {
    expect(parseTransitText(EX5)).toEqual({
      ok: true, totalMinutes: 9, transfers: 0, fare: null, attribution: null, unread: [],
      segments: [{ kind: "walk", minutes: 9, meters: 620 }],
    });
  });
  it("예 6: 출발 줄 없음 → 아무것도 읽지 않고 no_start", () => {
    expect(parseTransitText(EX6)).toEqual({ ok: false, reason: "no_start", totalMinutes: null, transfers: 0, fare: null, attribution: null, segments: [], unread: [] });
  });
});

describe("parseTransitText — 시험에 반드시 더할 것", () => {
  it("② `(정류장/역 n개)`와 `({이름})`", () => {
    const a = parseTransitText(EX1), b = parseTransitText(EX3);
    expect(a.segments[0]).toMatchObject({ stops: 4 });
    expect(b.segments[1]).toMatchObject({ stops: null });
  });
  it("③ 1시간 5분: 이동 분 줄과 머리 요약 둘 다", () => {
    const t = join("오후 1:00 - 오후 2:05(1시간 5분)", "출발: 가나역", "도착: 다라역", "오후 1:00", "가나역", "샘플선", "1시간 5분", "(정류장/역 9개)", "오후 2:05", "다라역");
    const r = parseTransitText(t);
    expect(r.totalMinutes).toBe(65);
    expect(r.segments[0]).toMatchObject({ kind: "ride", minutes: 65, stops: 9 });
    // 머리 요약이 없으면 이동 분 줄의 합
    expect(parseTransitText(t.split("\n").slice(1).join("\n")).totalMinutes).toBe(65);
  });
  it("④ 빈 문자열·공백만은 no_start", () => {
    for (const t of ["", "   \n \n"]) expect(parseTransitText(t)).toMatchObject({ ok: false, reason: "no_start", segments: [] });
  });
  it("읽은 구간이 0이면 no_segments(나머지는 빈 값)", () => {
    expect(parseTransitText(join("오후 1:00 - 오후 1:20(20분)", "출발: 가나역", "도착: 다라역", "알 수 없는 글"))).toEqual(
      { ok: false, reason: "no_segments", totalMinutes: null, transfers: 0, fare: null, attribution: null, segments: [], unread: [] });
  });
  it("⑤ 내리는 역·중간 역의 시각 줄이 역 줄 앞/뒤여도 같은 결과", () => {
    const base = parseTransitText(EX1);
    // 시각 줄이 역 줄 뒤로 간 모양을 역마다 하나씩(첫 타는 역 가나역은 제외 — 미확인 ⑥)
    for (const [t, st, rest] of [["오후 3:20", "다라역", "승강장 2"], ["오후 3:24", "다라남역", "샘플선 보통"], ["오후 3:41", "마바역", "도보"], ["오후 3:44", "마바공원", "요금: AB¥420"]]) {
      const after = EX1.replace(`${t}\n${st}\n${rest}`, `${st}\n${t}\n${rest}`);
      expect(after).not.toBe(EX1);
      expect(parseTransitText(after), `${st} 변형`).toEqual(base);
    }
    // 네 곳 모두 한꺼번에 뒤로 가도 같다
    const all = EX1.replace("오후 3:20\n다라역", "다라역\n오후 3:20").replace("오후 3:24\n다라남역", "다라남역\n오후 3:24").replace("오후 3:41\n마바역", "마바역\n오후 3:41").replace("오후 3:44\n마바공원", "마바공원\n오후 3:44");
    expect(parseTransitText(all)).toEqual(base);
  });
  it("⑥ 머리 요약 모양 줄이 출발 줄 앞에 있든 뒤에 있든 같은 총 시간", () => {
    const moved = EX1.replace("오후 3:05 - 오후 3:44(39분)\n", "").replace("\n오후 3:08\n", "\n오후 3:05 - 오후 3:44(39분)\n오후 3:08\n");
    // 뒤로 옮긴 요약은 머리 구역(출발 줄 바로 뒤)에서 읽혀 시각 줄 앞에 온다
    expect(parseTransitText(moved).totalMinutes).toBe(39);
    expect(parseTransitText(EX1).totalMinutes).toBe(39);
  });
  it("⑦ 출발 앞 개인 정보 줄은 결과 어디에도 남지 않는다", () => {
    const secret = "비밀사용자 가상집 서울시 000-9999 SECRETMEMO";
    const out = JSON.stringify(parseTransitText(`${secret}\n내 저장 장소 SECRETMEMO\n${EX1}`));
    expect(out).not.toContain("SECRETMEMO");
    expect(out).not.toContain("비밀사용자");
    expect(JSON.stringify(parseTransitText(`${secret}\n${EX6}`))).not.toContain("SECRETMEMO");
  });
  it("⑦ 읽지 못했을 때도 입력 글이 오류·객체에 섞이지 않고 던지지 않는다", () => {
    expect(() => parseTransitText("SECRETMEMO\n\u0000\uFFFF\n".repeat(50))).not.toThrow();
    expect(JSON.stringify(parseTransitText("SECRETMEMO\n출발: 가나역"))).not.toContain("SECRETMEMO");
  });
  it("⑩ 도보 없이 같은 역에서 바로 환승하면 내리는 곳이 새 이동의 타는 곳", () => {
    const t = join("출발: 가나역", "도착: 마바역", "오후 3:08", "가나역", "승강장 3", "가상선 쾌속", "12분", "(정류장/역 4개)",
      "오후 3:20", "다라역", "승강장 2", "승강장 변경 및 혼잡 안내", "샘플선 보통", "15분", "(정류장/역 6개)", "오후 3:41", "마바역");
    const r = parseTransitText(t);
    expect(r.segments).toEqual([
      ride(["가나역", "3번"], "가상선", "쾌속", 12, 4, ["다라역", "2번"]),
      ride(["다라역", "2번"], "샘플선", "보통", 15, 6, ["마바역", null]),
    ]);
    expect(r.transfers).toBe(1);
    expect(r.unread).toEqual([]);
  });
  it("내리는 곳 없이 끝난 이동은 alight null", () => {
    const r = parseTransitText(join("출발: 가나역", "도착: 다라역", "오후 1:00", "가나역", "샘플선", "10분", "(정류장/역 3개)"));
    expect(r.segments).toEqual([ride(["가나역", null], "샘플선", null, 10, 3, null)]);
  });
  it("승강장이 역 줄보다 앞에 오면 못 읽은 줄, 분 줄이 열린 이동 없이 오면 못 읽은 줄", () => {
    const r = parseTransitText(join("출발: 가나역", "도착: 다라역", "오후 1:00", "승강장 9", "5분", "도보", "약 3분"));
    expect(r.segments).toEqual([{ kind: "walk", minutes: 3, meters: null }]);
    expect(r.unread.map((u) => u.text)).toEqual(["승강장 9", "5분"]);
  });
  it("도보 줄 뒤가 값 줄이 아니면 도보 줄이 못 읽은 줄", () => {
    const r = parseTransitText(join("출발: 가나역", "도착: 다라역", "오후 1:00", "도보", "그냥 걸어요", "오후 1:05", "도보", "약 5분, 0.4 km"));
    expect(r.segments).toEqual([{ kind: "walk", minutes: 5, meters: 400 }]);
    expect(r.unread.map((u) => u.text)).toEqual(["도보"]);
  });
  it("출처 줄은 여러 줄이면 ' · '로 잇고, 출발 앞의 출처 모양 줄은 버린다", () => {
    const t = join("© 앞쪽 출처", EX5, "© 가상 지도", "Jorudan 제공");
    expect(parseTransitText(t).attribution).toBe("© 가상 지도 · Jorudan 제공");
  });
  it("CRLF 줄바꿈과 앞뒤 공백을 허용한다", () => {
    expect(parseTransitText(EX1.replace(/\n/g, "\r\n   ")).segments).toHaveLength(4);
  });
});

import {
  EDIT_ERR, buildCorrection, canConfirm, editSegment, correctionTitle, formatDistance, parseCount, previewItemsOf, previewHeader, rereadLine, segmentRows, transitDirectionsUrl, transitFixUrl,
} from "../src/transit-correction";

describe("구글 지도 길찾기 링크", () => {
  it("장소는 일본어 이름 + place_id, travelmode=transit, hl=ko", () => {
    const u = new URL(transitDirectionsUrl({ name: "가나 神社", lat: 34.1, lng: 135.2, placeId: "ChIJa" }, { name: "다라 公園", lat: 34.3, lng: 135.4 }));
    expect(`${u.origin}${u.pathname}`).toBe("https://www.google.com/maps/dir/");
    expect(Object.fromEntries(u.searchParams)).toEqual({
      api: "1", origin: "가나 神社", origin_place_id: "ChIJa", destination: "다라 公園", travelmode: "transit", hl: "ko",
    });
  });
  it("이름이 비면 좌표를 쓰고(빈 origin 금지), place_id만 홀로 두지 않는다", () => {
    const u = new URL(transitDirectionsUrl({ name: "  ", lat: 34.1, lng: 135.2, placeId: "x" }, { name: "", lat: 1, lng: 2 }));
    expect(u.searchParams.get("origin")).toBe("34.1,135.2");
    expect(u.searchParams.get("destination")).toBe("1,2");
    expect(u.searchParams.get("origin_place_id")).toBe("x");
    expect(u.searchParams.get("destination_place_id")).toBeNull();
  });
  it("구간 → 링크: 출발 지점은 좌표, 장소는 name_local(없으면 name_ko)", () => {
    const places = [
      { id: "a", name_ko: "에이", name_local: "A現", lat: 1, lng: 2, google_place_id: "pa" },
      { id: "b", name_ko: "비", name_local: "", lat: 3, lng: 4, google_place_id: null },
    ] as never;
    const start = { code: "s", name_ko: "출발지", lat: 9, lng: 8 };
    const l = (from: string, to: string) => ({ from, to }) as never;
    const u1 = new URL(transitFixUrl(l("start", "a"), places, start));
    expect(u1.searchParams.get("origin")).toBe("9,8");
    expect(u1.searchParams.get("destination")).toBe("A現");
    expect(u1.searchParams.get("destination_place_id")).toBe("pa");
    const u2 = new URL(transitFixUrl(l("a", "b"), places, start));
    expect(u2.searchParams.get("destination")).toBe("비");
    expect(transitFixUrl(l("zz", "b"), places, start)).toBe("");
  });
});

describe("미리보기·확정 값", () => {
  it("못 읽은 줄은 원래 자리(after)에 끼고 줄마다 행(타는 곳·이동·내리는 곳·도보)으로 펼쳐진다", () => {
    const p = parseTransitText(EX4);
    const items = previewItemsOf(p);
    expect(items.map((i) => (i.kind === "unread" ? `U:${i.text}` : i.seg.kind))).toEqual(["U:차내 와이파이", "ride", "U:혼잡도 낮음", "walk", "U:열차 지연 가능성 안내"]);
    const rows = items.flatMap((i) => (i.kind === "seg" ? segmentRows(i.seg) : []));
    expect(rows).toEqual([
      { part: "board", label: "타는 곳", value: "가나역 · 1번 승강장" },
      { part: "ride", label: "이동", value: "가상선 쾌속 · 13분 · 정거장 5개" },
      { part: "alight", label: "내리는 곳", value: "다라역 · 2번 승강장" },
      { part: "walk", label: "도보", value: "도보 12분 · 1.2km" },
    ]);
    expect(previewHeader(p.totalMinutes!, p.transfers, false)).toBe("총 32분 · 환승 없음");
    expect(previewHeader(39, 1, false)).toBe("총 39분 · 환승 1회");
    expect(previewHeader(9, 0, true)).toBe("총 9분 · 도보");
  });
  it("행선·정거장·승강장·거리가 없으면 그 부분만 빠지고, 행선은 고쳐 넣으면 보인다", () => {
    const r = segmentRows({ kind: "ride", board: { station: "가나역", platform: null }, line: "샘플선", service: null, headsign: "다라", minutes: 9, stops: null, alight: null });
    expect(r).toEqual([{ part: "board", label: "타는 곳", value: "가나역" }, { part: "ride", label: "이동", value: "샘플선 · 다라 방면 · 9분" }]);
    expect(segmentRows({ kind: "ride", board: { station: "가", platform: null }, line: "선", service: null, headsign: null, minutes: 1, stops: null, alight: null }, true).at(-1))
      .toEqual({ part: "alight", label: "내리는 곳", value: "" }); // 미리보기는 빈 내리는 곳도 줄을 낸다
    expect(segmentRows({ kind: "walk", minutes: 2, meters: null })).toEqual([{ part: "walk", label: "도보", value: "도보 2분" }]);
  });
  it("도보만인데 거리를 모르는 구간이 섞이면 거리는 비운다(일부만 합쳐 총거리처럼 보이지 않게)", () => {
    const items = previewItemsOf({ ...parseTransitText(EX5), segments: [{ kind: "walk", minutes: 5, meters: 300 }, { kind: "walk", minutes: 7, meters: null }] });
    const c = buildCorrection(items, { totalMinutes: null, fare: null, attribution: null })!;
    expect(c.meters).toBeNull();
    expect(correctionTitle(c)).toBe("도보 12분");
  });
  it("확정 값: 대중교통은 분·환승·둘째 줄·요금·출처, 못 읽은 줄은 빠진다", () => {
    const p = parseTransitText(EX1);
    const c = buildCorrection(previewItemsOf(p), p)!;
    expect(c).toMatchObject({ kind: "transit", minutes: 39, transfers: 1, route: "가나역 → 마바역", fareText: "요금 ¥420", attribution: "가상데이터 - 대중교통 데이터 생산자" });
    expect(correctionTitle(c)).toBe("대중교통 39분 · 환승 1회");
    expect(c.rows).toHaveLength(8);
    const q = parseTransitText(EX2);
    expect(correctionTitle(buildCorrection(previewItemsOf(q), q)!)).toBe("대중교통 21분 · 환승 없음");
    const w = parseTransitText(EX5);
    const cw = buildCorrection(previewItemsOf(w), w)!;
    expect(cw).toMatchObject({ kind: "walk", minutes: 9, route: null, fareText: null });
    expect(correctionTitle(cw)).toBe("도보 9분 · 620m");
    const u = parseTransitText(EX4);
    expect(buildCorrection(previewItemsOf(u), u)!.fareText).toBe("요금 ¥1,240");
  });
  it("사용자가 시간을 고치면 머리 요약 대신 구간 분의 합을 쓴다(totalMinutes null)", () => {
    const p = parseTransitText(EX1);
    expect(buildCorrection(previewItemsOf(p), { ...p, totalMinutes: null })!.minutes).toBe(34);
  });
  it("구간이 하나도 없으면 확정 못 함", () => {
    expect(canConfirm([])).toBe(false);
    expect(buildCorrection([{ id: 0, kind: "unread", text: "x" }], { totalMinutes: null, fare: null, attribution: null })).toBeNull();
    expect(canConfirm(previewItemsOf(parseTransitText(EX5)))).toBe(true);
  });
});

describe("고치기 입력 검사·다시 읽기", () => {
  it("시간 1~999, 정거장 1~99, 거리 숫자", () => {
    expect(parseCount("12", 1, 999)).toBe(12);
    expect(parseCount(" 5 ", 1, 99)).toBe(5);
    for (const t of ["0", "1000", "abc", "1.5", "-3", ""]) expect(parseCount(t, 1, 999)).toBeNull();
    expect(parseCount("0", 0, 99999)).toBe(0);
  });
  it("줄 하나만으로 뜻이 정해지는 도보 줄만 다시 읽힌다", () => {
    expect(rereadLine("도보 4분 · 250m")).toEqual({ kind: "walk", minutes: 4, meters: 250 });
    expect(rereadLine("약 5분, 0.4 km")).toEqual({ kind: "walk", minutes: 5, meters: 400 });
    expect(rereadLine("도보 3분")).toEqual({ kind: "walk", minutes: 3, meters: null });
    expect(rereadLine("혼잡도 낮음")).toBeNull();
    expect(rereadLine("12분")).toBeNull();
  });
  it("거리 표기는 legText와 같다(1000m 이상 km)", () => {
    expect(formatDistance(250)).toBe("250m");
    expect(formatDistance(1200)).toBe("1.2km");
  });
});

describe("editSegment: 줄 하나 고치기", () => {
  const ride = { kind: "ride", board: { station: "가나역", platform: "3번" }, line: "가상선", service: "쾌속", headsign: null, minutes: 12, stops: 4, alight: null } as const;
  it("이동: 노선·종류·행선·시간·정거장을 고치고 승강장은 숫자만 받아 번으로", () => {
    expect(editSegment(ride, "ride", { line: "새선", service: "", headsign: "다라", minutes: "20", stops: "" })).toEqual(
      { ok: true, seg: { ...ride, line: "새선", service: null, headsign: "다라", minutes: 20, stops: null } });
    expect(editSegment(ride, "board", { station: "마바역", platform: "승강장 7" })).toEqual({ ok: true, seg: { ...ride, board: { station: "마바역", platform: "7번" } } });
    expect(editSegment(ride, "board", { station: "", platform: "" })).toEqual({ ok: true, seg: { ...ride, board: { station: "가나역", platform: null } } });
  });
  it("내리는 곳이 빈 이동은 역 이름을 적으면 채워진다", () => {
    expect(editSegment(ride, "alight", { station: "다라역", platform: "2" })).toEqual({ ok: true, seg: { ...ride, alight: { station: "다라역", platform: "2번" } } });
    expect(editSegment(ride, "alight", { station: "" })).toEqual({ ok: true, seg: ride });
  });
  it("도보: 시간·거리 검사 — 틀리면 칸별 오류 글", () => {
    const w = { kind: "walk", minutes: 3, meters: null } as const;
    expect(editSegment(w, "walk", { minutes: "7", meters: "300" })).toEqual({ ok: true, seg: { kind: "walk", minutes: 7, meters: 300 } });
    expect(editSegment(w, "walk", { minutes: "0", meters: "x" })).toEqual({ ok: false, errors: { minutes: EDIT_ERR.minutes, meters: EDIT_ERR.meters } });
    expect(editSegment(ride, "ride", { minutes: "5", stops: "100" })).toEqual({ ok: false, errors: { stops: EDIT_ERR.stops } });
  });
});
