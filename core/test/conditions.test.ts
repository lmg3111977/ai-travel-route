import { describe, expect, it } from "vitest";
import { MUST_VISIT_MAX, PLACE_QUERY_MAX, addDays, baseCityRowText, buildRouteRequest, defaultConditions, formatTripDate, mustVisitRowText, rangeRowText, rangeSummary, searchPlaces } from "../src/conditions";
import { HttpError } from "../src/sse-client";

describe("여행 날짜 표시", () => {
  it("YYYY-MM-DD를 'M월 D일 (요일)'로", () => {
    expect(formatTripDate("2026-12-10")).toBe("12월 10일 (목)");
    expect(formatTripDate("2027-01-03")).toBe("1월 3일 (일)");
  });
});

describe("addDays", () => {
  it("달·해를 넘긴다", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2027-02-28", 2)).toBe("2027-03-02");
  });
});

describe("P2 이동 범위·걷기 적게·기준 도시", () => {
  it("기본 조건: range city · less_walking false · base_city auto, 요청 본문에 늘 들어간다", () => {
    const f = defaultConditions();
    expect(f).toMatchObject({ range: "city", less_walking: false, base_city: "auto" });
    const body = buildRouteRequest(f, { turnstile_token: null, exclude_ids: [] });
    expect(body).toMatchObject({ range: "city", less_walking: false, base_city: "auto" });
  });

  it("한 동네 위주 + 걷기 적게 → 본문 값과 접힌 줄·결과 요약 문구", () => {
    const f = { ...defaultConditions(), range: "near" as const, less_walking: true };
    expect(buildRouteRequest(f, {})).toMatchObject({ range: "near", less_walking: true });
    expect(rangeRowText(f)).toEqual({ text: "한 동네 위주 · 걷기 적게", dflt: false });
    expect(rangeSummary(f)).toBe("한 동네 위주 · 걷기 적게");
  });

  it("이동 범위 줄: 둘 다 기본일 때만 기본 표시", () => {
    const d = defaultConditions();
    expect(rangeRowText(d)).toEqual({ text: "시내 곳곳", dflt: true });
    expect(rangeRowText({ ...d, range: "far" })).toEqual({ text: "멀어도 괜찮아요", dflt: false });
    expect(rangeRowText({ ...d, less_walking: true })).toEqual({ text: "시내 곳곳 · 걷기 적게", dflt: false });
    expect(rangeSummary(d)).toBe("시내 곳곳");
  });

  it("기준 도시 줄: 자동은 기본, 오사카는 아님", () => {
    expect(baseCityRowText("auto")).toEqual({ text: "자동", dflt: true });
    expect(baseCityRowText("osaka")).toEqual({ text: "오사카", dflt: false });
  });
});

describe("P4 꼭 갈 곳", () => {
  it("상수와 기본값: 상한 3·검색어 50자, must_visit 빈 목록, start_point 없음", () => {
    expect([MUST_VISIT_MAX, PLACE_QUERY_MAX]).toEqual([3, 50]);
    const f = defaultConditions();
    expect(f.must_visit).toEqual([]);
    expect(f).not.toHaveProperty("start_point");
  });
  it("요청 본문에 must_visit이 복사돼 들어가고 start_point는 없다", () => {
    const f = { ...defaultConditions(), must_visit: ["pl_a", "pl_b"] };
    const body = buildRouteRequest(f, {});
    expect(body.must_visit).toEqual(["pl_a", "pl_b"]);
    expect(body.must_visit).not.toBe(f.must_visit);
    expect(body).not.toHaveProperty("start_point");
  });
  it("접힌 줄: 0개 없음 · 1개 이름 · 2~3개 '첫 이름 외 N곳'", () => {
    expect(mustVisitRowText([])).toBe("없음");
    expect(mustVisitRowText(["도톤보리"])).toBe("도톤보리");
    expect(mustVisitRowText(["도톤보리", "쿠로몬시장"])).toBe("도톤보리 외 1곳");
    expect(mustVisitRowText(["a", "b", "c"])).toBe("a 외 2곳");
  });
});

describe("searchPlaces", () => {
  const items = [{ id: "pl_a", name_ko: "도톤보리", name_local: "道頓堀", theme: "sight", area: "난바" }];
  it("GET /api/places/search?city&q&limit(기본 8)을 부르고 목록을 돌려준다(주소 끝 / 정리, 한글 검색어 인코딩)", async () => {
    let url = "", init: RequestInit | undefined;
    const fake = (async (u: string, i: RequestInit) => { url = u; init = i; return new Response(JSON.stringify(items)); }) as unknown as typeof fetch;
    const ctl = new AbortController();
    expect(await searchPlaces("http://x//", "osaka", "도톤", { fetch: fake, signal: ctl.signal })).toEqual(items);
    const u = new URL(url);
    expect(u.origin + u.pathname).toBe("http://x/api/places/search");
    expect(Object.fromEntries(u.searchParams)).toEqual({ city: "osaka", q: "도톤", limit: "8" });
    expect(init?.signal).toBe(ctl.signal);
    await searchPlaces("http://x", "osaka", "a", { fetch: fake, limit: 3 });
    expect(new URL(url).searchParams.get("limit")).toBe("3");
  });
  it("거절(422·429·503)은 HttpError(상태, 본문)", async () => {
    const fake = (async () => new Response("너무 많아요", { status: 429 })) as unknown as typeof fetch;
    const err = await searchPlaces("http://x", "osaka", "a", { fetch: fake }).catch((e) => e);
    expect(err).toBeInstanceOf(HttpError);
    expect([err.status, err.body]).toEqual([429, "너무 많아요"]);
  });
});
