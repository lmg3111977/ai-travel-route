import { describe, expect, it } from "vitest";
import {
  cleanCustomName, customKey, customPlaceRefs, isCustomId, isCustomPick, isDuplicateCustom, japaneseLang, splitPicks,
  type CustomPick,
} from "../src/custom-place";
import { buildRouteRequest, defaultConditions } from "../src/conditions";
import { addSeen, buildReplaceRequest } from "../src/replace";
import { mustVisitUnmatchedNotice } from "../src/must-visit-notice";
import { placeMapsUrl } from "../src/timeline";
import { initialRouteState } from "../src/route-state";
import type { Place } from "../src/contract";

const pick = (name: string, lat = 34.6687, lng = 135.5013, gid: string | null = null): CustomPick =>
  ({ id: `custom:${name}`, custom: true, name_ko: name, lat, lng, google_place_id: gid });
const custom = (id: string, name: string, extra: Partial<Place> = {}): Place => ({
  type: "place", id, name_ko: name, name_local: "", theme: "sight", lat: 34.67, lng: 135.5, badges: [],
  price_band: null, closed_unknown: true, google_place_id: null, ...extra,
});

describe("cleanCustomName (서버 _clean_custom_name과 같은 정리)", () => {
  it("연속 공백은 한 칸, 앞뒤 공백은 뗀다", () => {
    expect(cleanCustomName("  도톤보리   글리코  ")).toBe("도톤보리 글리코");
  });
  it("제어문자는 공백으로, 서식 문자(Cf)는 지운다", () => {
    expect(cleanCustomName("a\u0000b\u200Bc\nd")).toBe("a bc d");
  });
  it("URL과 꺾쇠는 지운다", () => {
    expect(cleanCustomName("카페 https://x.com/a 오사카")).toBe("카페 오사카");
    expect(cleanCustomName("<b>카페</b>")).toBe("b 카페 /b");
  });
  it("정리 뒤 비거나 60자를 넘으면 null", () => {
    expect(cleanCustomName("   ")).toBeNull();
    expect(cleanCustomName("https://example.com")).toBeNull();
    expect(cleanCustomName("가".repeat(60))).toBe("가".repeat(60));
    expect(cleanCustomName("가".repeat(61))).toBeNull();
  });
  it("글자 수는 코드 포인트로 센다(이모지 한 글자 = 1)", () => {
    expect(cleanCustomName("😀".repeat(60))).not.toBeNull();
    expect(cleanCustomName("😀".repeat(61))).toBeNull();
  });
});

describe("중복 판정(서버 _custom_key·google_place_id와 같은 규칙)", () => {
  it("공백·대소문자 차이와 소수 5자리 안쪽 좌표 차이는 같은 곳", () => {
    expect(customKey(pick("Cafe  Bar", 34.668701, 135.501301))).toBe(customKey(pick("cafebar", 34.668699, 135.501299)));
  });
  it("이름이나 좌표(5자리)가 다르면 다른 곳", () => {
    expect(customKey(pick("a"))).not.toBe(customKey(pick("b")));
    expect(customKey(pick("a", 34.66871))).not.toBe(customKey(pick("a", 34.66872)));
  });
  it("같은 구글 번호면 이름·좌표가 달라도 중복, 번호 없으면 키로 본다", () => {
    expect(isDuplicateCustom([pick("a", 1, 1, "ChIJx")], pick("b", 2, 2, "ChIJx"))).toBe(true);
    expect(isDuplicateCustom([pick("a", 1, 1, "ChIJx")], pick("b", 2, 2, "ChIJy"))).toBe(false);
    expect(isDuplicateCustom([pick("A b")], pick("a  B"))).toBe(true);
    expect(isDuplicateCustom([pick("a")], pick("b"))).toBe(false);
  });
});

describe("선택 목록 → 요청 값", () => {
  const db = { id: "pl_a", name_ko: "도톤보리", name_local: "", theme: "sight" as const, area: null };
  it("우리 장소 id와 지도에서 고른 곳을 나눈다(고른 곳이 구글 번호 없으면 키를 빼고, 규칙 밖 번호도 뺀다)", () => {
    const r = splitPicks([db, pick("카페", 34.6, 135.5, "ChIJ-ok_1"), pick("바", 34.7, 135.6, "bad id!"), pick("라멘")]);
    expect(r.ids).toEqual(["pl_a"]);
    expect(r.custom).toEqual([
      { name: "카페", lat: 34.6, lng: 135.5, google_place_id: "ChIJ-ok_1" },
      { name: "바", lat: 34.7, lng: 135.6 },
      { name: "라멘", lat: 34.6687, lng: 135.5013 },
    ]);
    expect(isCustomPick(db)).toBe(false);
    expect(isCustomPick(pick("x"))).toBe(true);
  });
  it("buildRouteRequest: 고른 곳이 있을 때만 custom_must_visit 키를 넣는다", () => {
    const f = defaultConditions();
    expect(buildRouteRequest(f, {})).not.toHaveProperty("custom_must_visit");
    expect(buildRouteRequest(f, { custom_must_visit: [] })).not.toHaveProperty("custom_must_visit");
    const c = [{ name: "카페", lat: 1, lng: 2 }];
    expect(buildRouteRequest(f, { custom_must_visit: c }).custom_must_visit).toEqual(c);
  });
});

describe("pl_custom_* 장소 처리", () => {
  it("isCustomId", () => {
    expect(isCustomId("pl_custom_1")).toBe(true);
    expect(isCustomId("pl_custom_12")).toBe(true);
    expect(isCustomId("pl_customs")).toBe(false);
    expect(isCustomId("pl_a")).toBe(false);
  });
  it("이미 본 장소(addSeen)에는 pl_custom_*를 넣지 않는다", () => {
    expect(addSeen(["pl_a"], ["pl_custom_1", "pl_b", "pl_custom_2"])).toEqual(["pl_a", "pl_b"]);
  });
  it("customPlaceRefs: 루트에 남은 pl_custom_*만 id·이름·좌표·구글 번호로", () => {
    const places = [custom("pl_custom_2", "카페 A", { lat: 34.1, lng: 135.1, google_place_id: "ChIJz" }), { ...custom("pl_a", "x"), name_local: "x" }, custom("pl_custom_3", "라멘")];
    expect(customPlaceRefs(places, ["pl_custom_2", "pl_a"])).toEqual([
      { id: "pl_custom_2", name: "카페 A", lat: 34.1, lng: 135.1, google_place_id: "ChIJz" },
    ]);
    expect(customPlaceRefs(places, ["pl_a"])).toEqual([]);
  });
  it("buildReplaceRequest: 지금 루트에 pl_custom_*가 있으면 custom_places를 보내고, 없으면 키가 없다", () => {
    const s = { ...initialRouteState(), places: [custom("pl_custom_1", "카페"), { ...custom("pl_b", "b"), name_local: "b" }] };
    const withCustom = buildReplaceRequest(s, "r1", "pl_b", ["pl_a", "pl_custom_1"], null);
    expect(withCustom.custom_places).toEqual([{ id: "pl_custom_1", name: "카페", lat: 34.67, lng: 135.5 }]);
    expect(withCustom.exclude_ids).toEqual(["pl_a"]); // 임시 번호는 본 장소로 보내지 않는다
    const only = { ...s, places: [{ ...custom("pl_b", "b"), name_local: "b" }] };
    expect(buildReplaceRequest(only, "r1", "pl_b", [], null)).not.toHaveProperty("custom_places");
  });
  it("바꾸는 카드가 pl_custom_*여도 나머지(와 그 카드 자신)를 모두 보낸다", () => {
    const s = { ...initialRouteState(), places: [custom("pl_custom_1", "카페"), custom("pl_custom_2", "바")] };
    const req = buildReplaceRequest(s, "r1", "pl_custom_1", [], null);
    expect(req.custom_places?.map((c) => c.id)).toEqual(["pl_custom_1", "pl_custom_2"]);
  });
});

describe("placeMapsUrl 지도에서 고른 곳(name_local이 빈 문자열)", () => {
  it("name_local이 비면 name_ko로, 번호가 있으면 query_place_id도", () => {
    expect(placeMapsUrl(custom("pl_custom_1", "카페 A", { google_place_id: "ChIJx" }))).toBe(
      "https://www.google.com/maps/search/?api=1&query=%EC%B9%B4%ED%8E%98%20A&query_place_id=ChIJx");
  });
  it("번호가 없으면 좌표로(이름이 있어도 지금까지처럼 좌표)", () => {
    expect(placeMapsUrl(custom("pl_custom_1", "카페 A"))).toBe("https://www.google.com/maps/search/?api=1&query=34.67%2C135.5");
  });
  it("이름이 둘 다 비어도 query가 비지 않는다(좌표 + 번호)", () => {
    const url = placeMapsUrl(custom("pl_custom_1", "  ", { google_place_id: "ChIJx" }));
    expect(url).toBe("https://www.google.com/maps/search/?api=1&query=34.67%2C135.5&query_place_id=ChIJx");
    expect(url).not.toMatch(/query=(&|$)/);
  });
});

describe("japaneseLang (이름이 한글이 아닐 때 lang=ja)", () => {
  it("가나·한자만이면 ja, 한글이나 영문이 섞이면 없음", () => {
    expect(japaneseLang("道頓堀")).toBe("ja");
    expect(japaneseLang("たこ焼き 本店")).toBe("ja");
    expect(japaneseLang("도톤보리")).toBeUndefined();
    expect(japaneseLang("Cafe ABC")).toBeUndefined();
    expect(japaneseLang("카페 道頓堀")).toBeUndefined();
  });
});

describe("mustVisitUnmatchedNotice 지도에서 고른 곳 줄", () => {
  const far = "고른 도시에서 너무 멀어 넣지 못했어요";
  const sentence = "꼭 갈 곳 줄의 [지도에서 고르기]로 다른 곳을 고를 수 있어요.";
  it("고른 곳 줄만이면 새 문장 하나만(기존 문장 없음), 줄 끝에 출처 표시 대상", () => {
    const n = mustVisitUnmatchedNotice(["도쿄 타워"], ["도쿄 타워"])!;
    expect(n.items).toEqual([{ text: `'도쿄 타워' — ${far}`, custom: true }]);
    expect(n.details).toEqual([sentence]);
  });
  it("우리 장소·문장 줄과 섞이면 기존 문장 다음에 새 문장(문장은 최대 둘)", () => {
    const n = mustVisitUnmatchedNotice(["없는곳", "도쿄 타워"], ["도쿄 타워"])!;
    expect(n.title).toBe("꼭 갈 곳 2곳을 찾지 못했어요");
    expect(n.items.map((i) => i.custom)).toEqual([false, true]);
    expect(n.details).toEqual(["'꼭 갈 곳' 줄에서 장소 이름으로 찾아 고를 수 있어요.", sentence]);
  });
  it("보낸 이름과 글자가 다르면 기존 줄(등록된 장소에서 찾지 못함)로 둔다", () => {
    const n = mustVisitUnmatchedNotice(["도쿄 타워"], ["도쿄타워"])!;
    expect(n.items).toEqual([{ text: "'도쿄 타워' — 등록된 장소에서 찾지 못했어요", custom: false }]);
  });
  it("4곳 이상이면 줄 3개 + more", () => {
    const n = mustVisitUnmatchedNotice(["a", "b", "c", "d"], ["d"])!;
    expect(n.items).toHaveLength(3);
    expect(n.more).toBe(1);
  });
});
