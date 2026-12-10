import type { CustomMustVisit, CustomPlaceRef, Place, PlaceSearchItem } from "./contract";

/** D-081 지도에서 고른 꼭 갈 곳. 구글 이름·좌표는 화면 메모리와 요청에만 둔다(D-083: 저장소·주소·서버 보관 금지). */
export interface CustomPick {
  id: string; // 화면 안 칩 키(보관하지 않음)
  custom: true;
  name_ko: string; // 구글 이름 그대로(서버와 같은 정리를 거친 글자)
  lat: number;
  lng: number;
  google_place_id: string | null;
}
/** 꼭 갈 곳 칩: 우리 장소(검색)와 지도에서 고른 곳이 한 줄에 고른 순서로 섞인다. */
export type MustPick = PlaceSearchItem | CustomPick;
export const isCustomPick = (p: MustPick): p is CustomPick => "custom" in p;

/** 서버 임시 장소 id(contract.py CUSTOM_ID_PREFIX = "pl_custom_"). */
export const CUSTOM_ID = /^pl_custom_[0-9]{1,2}$/;
export const isCustomId = (id: string) => CUSTOM_ID.test(id);
const CUSTOM_NAME_MAX = 60;
const GOOGLE_ID = /^[A-Za-z0-9_-]+$/;
const URL_RE = /(?:https?:\/\/|(?<![A-Za-z0-9])www\.)\S*/gi;

/** 서버 `_clean_custom_name`과 같은 정리: 서식 문자(Cf) 삭제 · 제어문자(Cc)는 공백 · URL·꺾쇠 제거 · 공백 정리. 정리 뒤 1~60자가 아니면 null. */
export function cleanCustomName(raw: string): string | null {
  const v = raw.replace(/\p{Cf}/gu, "").replace(/\p{Cc}/gu, " ")
    .replace(URL_RE, " ").replace(/[<>＜＞﹤﹥]/g, " ").replace(/\s+/g, " ").trim();
  const n = [...v].length;
  return n >= 1 && n <= CUSTOM_NAME_MAX ? v : null;
}

const r5 = (x: number) => String(Number(x.toFixed(5)));
/** 서버 `_custom_key`: 소수 5자리 좌표 + 공백 뺀 소문자 이름. */
export const customKey = (c: Pick<CustomPick, "name_ko" | "lat" | "lng">) =>
  `${r5(c.lat)}|${r5(c.lng)}|${c.name_ko.replace(/\s+/g, "").toLowerCase()}`;
/** 같은 곳인지: 같은 구글 번호이거나 키가 같다(서버가 합치는 기준과 같게). */
export function isDuplicateCustom(list: readonly CustomPick[], c: CustomPick): boolean {
  return list.some((o) => (!!c.google_place_id && c.google_place_id === o.google_place_id) || customKey(c) === customKey(o));
}

/** 칩 목록 → 요청 값. 구글 번호는 서버 규칙(영문·숫자·_·-)에 맞을 때만 보낸다. */
export function splitPicks(picks: readonly MustPick[]): { ids: string[]; custom: CustomMustVisit[] } {
  const ids: string[] = [], custom: CustomMustVisit[] = [];
  for (const p of picks) {
    if (!isCustomPick(p)) { ids.push(p.id); continue; }
    custom.push({ name: p.name_ko, lat: p.lat, lng: p.lng,
      ...(p.google_place_id && GOOGLE_ID.test(p.google_place_id) ? { google_place_id: p.google_place_id } : {}) });
  }
  return { ids, custom };
}

/** 바꾸기 요청용: 지금 루트(kept_ids)에 남은 pl_custom_* 장소의 이름·좌표(화면 메모리 = 결과 상태의 장소). */
export function customPlaceRefs(places: readonly Place[], keptIds: readonly string[]): CustomPlaceRef[] {
  const kept = new Set(keptIds);
  return places.filter((p) => isCustomId(p.id) && kept.has(p.id)).map((p) => ({
    id: p.id, name: cleanCustomName(p.name_ko) ?? p.name_ko, lat: p.lat, lng: p.lng,
    ...(p.google_place_id && GOOGLE_ID.test(p.google_place_id) ? { google_place_id: p.google_place_id } : {}),
  }));
}

/** 이름이 한글 없이 가나·한자뿐이면 "ja"(일본 현지명 표시 요소의 lang, 접근성 R8). */
export function japaneseLang(name: string): "ja" | undefined {
  return !/[\u3131-\u318E\uAC00-\uD7A3]/.test(name) && /[\u3040-\u30FF\u4E00-\u9FFF]/.test(name) ? "ja" : undefined;
}
