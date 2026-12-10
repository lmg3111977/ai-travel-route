import { customPlaceRefs, isCustomId } from "./custom-place";
import { EXCLUDE_MAX, type ErrorBody, type Place, type ReplaceRequest, type ReplaceResponse } from "./contract";
import { errorNotice } from "./notices";
import { dayPlaces, isMultiDay, type RouteState } from "./route-state";
import { HttpError } from "./sse-client";

/** R2a: 이미 본 장소 id. 서버 RouteRequest.exclude_ids 상한(contract.py EXCLUDE_MAX)과 같게. */
export const SEEN_MAX = EXCLUDE_MAX;
const SEEN_KEY = "ai-travel:seen-ids";
const PLACE_ID = /^pl_[A-Za-z0-9_]{1,60}$/;

/** 새로 본 id를 뒤에 붙인다(다시 본 id도 맨 뒤로). 넘치면 오래된 것부터 버려 SEEN_MAX개만 남긴다. */
export function addSeen(seen: string[], ids: string[], max = SEEN_MAX): string[] {
  const fresh = new Set(ids.filter((id) => !isCustomId(id))); // D-081: pl_custom_N은 요청마다 다시 매겨져 다른 장소를 가리키므로 본 장소로 두지 않는다
  return [...seen.filter((id) => !fresh.has(id)), ...fresh].slice(-max);
}

type GetStore = Pick<Storage, "getItem">;
type SetStore = Pick<Storage, "setItem">;

/** sessionStorage(탭을 닫으면 사라짐)에서 읽는다. 없거나 깨졌으면 빈 목록. 형식이 틀린 id는 버린다. */
export function loadSeen(storage: GetStore | undefined): string[] {
  try {
    const v = JSON.parse(storage?.getItem(SEEN_KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && PLACE_ID.test(x)).slice(-SEEN_MAX) : [];
  } catch {
    return [];
  }
}

export function saveSeen(storage: SetStore | undefined, ids: string[]): void {
  try {
    storage?.setItem(SEEN_KEY, JSON.stringify(ids));
  } catch { /* 저장 공간이 막혀도 이번 화면에서는 메모리 값으로 계속 */ }
}

/** POST /api/routes/replace(JSON). 거절(4xx·5xx)은 HttpError(본문 = ErrorBody). */
export async function replaceRoute(baseUrl: string, req: ReplaceRequest,
  opts: { fetch?: typeof fetch; signal?: AbortSignal } = {}): Promise<ReplaceResponse> {
  const res = await (opts.fetch ?? fetch)(`${baseUrl.replace(/\/+$/, "")}/api/routes/replace`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
    signal: opts.signal,
  });
  if (!res.ok) throw new HttpError(res.status, await res.text());
  return (await res.json()) as ReplaceResponse;
}

/** P5 바꾸기 요청: 단일 루트는 지금까지와 같고, 여러 날이면 day(지금 탭의 날)와 그날 루트의 장소 id만 kept_ids로 보낸다. */
export function buildReplaceRequest(s: RouteState, recId: string, replaceId: string, exclude: string[], day: number | null): ReplaceRequest {
  const multi = isMultiDay(s) && day != null;
  const kept = multi ? dayPlaces(s, day) : s.places;
  const customs = customPlaceRefs(kept, kept.map((p) => p.id));
  return {
    rec_id: recId, replace_id: replaceId,
    kept_ids: kept.map((p) => p.id),
    exclude_ids: exclude.filter((id) => !isCustomId(id)).slice(-EXCLUDE_MAX),
    ...(multi ? { day } : {}),
    ...(customs.length ? { custom_places: customs } : {}), // D-081: 서버는 임시 장소를 저장하지 않아 화면 메모리 값을 다시 보낸다
  };
}

/** 바꾸기 응답 → 화면 상태(순수 함수). 장소는 새 루트 순서로, 구간은 통째로 바꾸고 바뀐 장소의 소개는 지운다.
 * 여러 날이면(응답 route에 day가 있거나 day를 넘김) 그날의 장소·소개·루트만 바꾸고 다른 날은 그대로 둔다. */
export function applyReplace(s: RouteState, r: ReplaceResponse, day: number | null = null): RouteState {
  const d = r.route.day ?? r.place.day ?? day;
  if (isMultiDay(s)) return d != null ? applyReplaceDay(s, r, d) : s; // 일차를 모르면 다른 날을 덮어쓰지 않고 그대로 둔다
  const byId = new Map<string, Place>(s.places.filter((p) => p.id !== r.replaced_id).map((p) => [p.id, p]));
  byId.set(r.place.id, r.place);
  const { [r.replaced_id]: _gone, ...intros } = s.intros;
  return {
    ...s,
    places: r.route.order.map((id) => byId.get(id)).filter((p): p is Place => !!p),
    legs: r.route.legs,
    start: r.route.start !== undefined ? r.route.start : s.start,
    // 휴무인 꼭 갈 곳을 바꾸면 그 줄을 띠에서 지운다(비면 띠가 사라짐, 결과.md 5절)
    mustVisitClosed: s.mustVisitClosed.filter((c) => c.id !== r.replaced_id),
    intros: { ...intros, [r.intro.id]: r.intro },
  };
}

function applyReplaceDay(s: RouteState, r: ReplaceResponse, day: number): RouteState {
  const { [r.replaced_id]: _gone, ...intros } = s.intros;
  const place: Place = { ...r.place, day };
  const prev = s.dayRoutes.find((x) => x.day === day);
  const next = {
    day, order: r.route.order, legs: r.route.legs,
    start: r.route.start !== undefined ? r.route.start : prev?.start ?? null,
    region: r.route.region ?? prev?.region ?? null, baseCity: r.route.base_city ?? prev?.baseCity ?? null,
    relaxed: r.route.relaxed ?? prev?.relaxed ?? [],
  };
  return {
    ...s,
    places: s.places.map((p) => (p.id === r.replaced_id ? place : p)),
    dayRoutes: s.dayRoutes.map((x) => (x.day === day ? next : x)),
    // 그 날짜의 휴무 줄만 지운다(day와 id가 모두 같은 줄)
    mustVisitClosed: s.mustVisitClosed.filter((c) => !(c.id === r.replaced_id && (c.day == null || c.day === day))),
    intros: { ...intros, [r.intro.id]: r.intro },
  };
}

/** 바꾸기 실패를 카드 아래 한 줄 안내로. */
export function replaceErrorText(e: unknown): string {
  const retry = "바꾸지 못했어요. 잠시 뒤 다시 시도해 주세요.";
  if (!(e instanceof HttpError)) return retry;
  let body: ErrorBody | null = null;
  try { body = JSON.parse(e.body) as ErrorBody; } catch { return retry; }
  if (body?.type !== "error") return retry;
  if (body.code === "NOT_ENOUGH_CANDIDATES") return "같은 테마로 바꿀 곳이 더 없어요.";
  if (body.code === "INTERNAL" || body.code === "UPSTREAM_TIMEOUT") return retry;
  // 바꾸기 전용 IP 제한(replace:ip). 추천 한도 문구("루트를 너무 많이 만들었어요")는 바꾸기에 맞지 않는다
  if (body.code === "RATE_LIMITED") return "잠깐 사이에 너무 많이 바꿨어요. 한 시간쯤 뒤에 다시 시도해 주세요.";
  // 바꾸기 상한은 서버 문구가 무엇이 막혔는지(바꾸기만인지 지도 전체인지) 말한다: 제목을 붙이면 서로 어긋날 수 있다
  if (body.code === "DAILY_CAP" && body.hint) return body.hint;
  const n = errorNotice(body.code, body.hint, body.cap);
  return `${n.title}. ${n.detail}`;
}
