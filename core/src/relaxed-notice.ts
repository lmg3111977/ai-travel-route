import type { Range, Relaxed } from "./contract";
import { rangeName } from "./conditions";

export interface RelaxedNotice {
  title: string;
  lines: string[]; // 일어난 경우마다 한 줄(radius → leg_cap → count 순)
}

/** 결과 화면 완화 안내(결과.md 5절): 서버가 후보 부족으로 조건을 풀었을 때만 있다. 비었거나 없으면 null.
 * 제목은 하나(count > leg_cap > radius), 본문은 일어난 일마다 한 줄. */
export function relaxedNotice(relaxed: readonly Relaxed[] | undefined, range: Range, placeCount: number): RelaxedNotice | null {
  const has = (k: Relaxed) => !!relaxed?.includes(k);
  const lines: string[] = [];
  if (has("radius")) lines.push(`'${rangeName(range)}' 안에서는 맞는 곳이 모자라 조금 더 넓게 골랐어요.`);
  if (has("leg_cap")) lines.push("가까운 곳만으로는 루트를 잇기 어려워 한 구간 이동을 평소보다 길게 잡았어요.");
  if (has("count")) lines.push("조건에 맞는 곳이 모자라 평소보다 적게 골랐어요.");
  if (!lines.length) return null;
  const title = has("count") ? `${placeCount}곳으로 골랐어요` : has("leg_cap") ? "이동이 긴 구간이 있어요" : "찾는 범위를 넓혔어요";
  return { title, lines };
}
