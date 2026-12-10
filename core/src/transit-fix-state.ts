// 대중교통 보정 값의 화면 상태(순수 함수, 결과.md 5-1-8): 이 브라우저 메모리에만 두고 저장소·서버·AI 요청에 싣지 않는다.
// 키 = 추천 번호(rec_id) + 날(day, 단일 루트는 0) + from→to. 루트가 다시 짜여 키가 안 맞으면 저절로 버려진다.
import type { Leg } from "./contract";
import { isMultiDay, type RouteState } from "./route-state";
import type { Correction } from "./transit-correction";

export interface FixState {
  recId: string | null;
  items: Record<string, Correction>;
  dismissed: boolean;  // 터치·모바일 안내 배너를 닫았는가(같은 추천 안에서만)
  doneHidden: boolean; // 완료 문구가 3초 뒤 사라졌는가(같은 결과에서 다시 안 나옴)
}

export const emptyFix = (): FixState => ({ recId: null, items: {}, dismissed: false, doneHidden: false });
const keyOf = (day: number | null, leg: Pick<Leg, "from" | "to">) => `${day ?? 0}|${leg.from}|${leg.to}`;

export interface EstLeg { day: number | null; leg: Leg }
/** 결과의 추정 대중교통 구간(`transit_est` + `estimated`), 여러 날은 날짜 순서. 도보 [추정]은 대상이 아니다. */
export function estimatedLegs(s: RouteState): EstLeg[] {
  const est = (day: number | null, legs: Leg[]) => legs.filter((l) => l.mode === "transit_est" && l.estimated).map((leg) => ({ day, leg }));
  return isMultiDay(s) ? s.dayRoutes.flatMap((d) => est(d.day, d.legs)) : est(null, s.legs);
}

export const correctionFor = (f: FixState, day: number | null, leg: Pick<Leg, "from" | "to">): Correction | null => f.items[keyOf(day, leg)] ?? null;
export const isCorrected = (f: FixState, day: number | null, leg: Pick<Leg, "from" | "to">): boolean => keyOf(day, leg) in f.items;
export const setCorrection = (f: FixState, day: number | null, leg: Pick<Leg, "from" | "to">, c: Correction): FixState =>
  ({ ...f, items: { ...f.items, [keyOf(day, leg)]: c } });
export function removeCorrection(f: FixState, day: number | null, leg: Pick<Leg, "from" | "to">): FixState {
  const { [keyOf(day, leg)]: _gone, ...items } = f.items;
  return { ...f, items };
}
export const dismissBanner = (f: FixState): FixState => ({ ...f, dismissed: true });

export const pendingLegs = (s: RouteState, f: FixState): EstLeg[] => estimatedLegs(s).filter((e) => !isCorrected(f, e.day, e.leg));
/** 지금 결과에서 보정한 구간 수. */
export const correctedCount = (s: RouteState, f: FixState): number => estimatedLegs(s).length - pendingLegs(s, f).length;

/**
 * 새 결과 상태에 맞춰 보정 값을 정리한다.
 * 새 추천(rec_id가 달라짐)이면 전부 버리고, 같은 추천 안(바꾸기)이면 새 루트에 같은 from→to가 남은 구간만 유지한다(dropped = 버려진 수).
 * 추정 구간이 남아 있으면 완료 문구 숨김을 풀어 배너가 다시 나오게 한다.
 */
export function reconcileFix(f: FixState, s: RouteState): { fix: FixState; dropped: number } {
  if (f.recId !== s.recId) return { fix: { ...emptyFix(), recId: s.recId }, dropped: 0 };
  const alive = new Set(estimatedLegs(s).map((e) => keyOf(e.day, e.leg)));
  const items: Record<string, Correction> = {};
  let dropped = 0;
  for (const [k, v] of Object.entries(f.items)) { if (alive.has(k)) items[k] = v; else dropped++; }
  const anyPending = [...alive].some((k) => !(k in items));
  const hidden = anyPending ? false : f.doneHidden;
  if (!dropped && hidden === f.doneHidden) return { fix: f, dropped }; // 바뀐 게 없으면 같은 객체(불필요한 화면 갱신 방지)
  return { fix: { ...f, items, doneHidden: hidden }, dropped };
}

export interface Banner { kind: "none" | "pending" | "touch" | "done"; n: number; c: number }
/** 배너 모양: 데스크톱(보정 가능)은 남은 수 → 모두 끝나면 완료 문구, 터치·모바일은 안내(닫으면 같은 추천에서 안 보임). */
export function bannerOf(f: FixState, s: RouteState, desktop: boolean): Banner {
  const total = estimatedLegs(s).length, n = pendingLegs(s, f).length, c = total - n;
  if (!total || s.phase !== "done") return { kind: "none", n, c }; // 추천이 다 올 때까지는 수가 바뀌므로 보이지 않는다
  if (!desktop) return { kind: n > 0 && !f.dismissed ? "touch" : "none", n, c };
  if (n > 0) return { kind: "pending", n, c };
  return { kind: c > 0 && !f.doneHidden ? "done" : "none", n, c };
}

// ───── 화면 읽기 알림·배너 문구(문구_용어집.md 3-3절과 같은 글) ─────
export const fixText = {
  bannerPending: (n: number) => `대중교통 ${n}구간이 추정값이에요`,
  bannerButton: "실제 정보로 보정하기",
  bannerTouch: "컴퓨터에서 실제 정보로 보정할 수 있어요",
  bannerDone: (c: number) => `대중교통 ${c}구간을 모두 보정했어요`,
  read: (a: number, b: number) => `읽은 줄 ${a}개, 읽지 못한 줄 ${b}개예요.`,
  confirmed: (from: string, to: string, walkOnly: boolean, minutes: number, remaining: number, total: number) =>
    `${from} → ${to} 구간을 보정했어요. ${walkOnly ? "도보" : "대중교통"} ${minutes}분이에요. ${remaining > 0 ? `남은 추정 구간은 ${remaining}곳이에요.` : `대중교통 ${total}구간을 모두 보정했어요.`}`,
  dropped: (n: number) => `장소를 바꿔서 일부 구간의 보정이 사라졌어요. 추정 구간은 ${n}곳이에요.`,
} as const;
