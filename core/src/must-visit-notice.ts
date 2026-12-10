import type { MustVisitClosed } from "./contract";

const WEEKDAY_KO = "월화수목금토일"; // ISO 1=월 ~ 7=일
const UNMATCHED_LINES = 3; // 화면에 보이는 줄 수(넘으면 "외 N곳")

export interface MustVisitClosedNotice { title: string; items: string[]; detail: string }
export interface MustVisitUnmatchedNotice { title: string; items: UnmatchedLine[]; more: number; details: string[] }

/** 결과 안내 띠: 꼭 갈 곳이 여행 날짜 요일에 쉴 때(결과.md 5절). 루트에는 그대로 있고 사실만 알린다. 비었으면 null.
 * 여행 날짜와 같은 요일이면 "7/12(일) 휴무", 다르면 "일요일 휴무". */
export function mustVisitClosedNotice(closed: readonly MustVisitClosed[], tripDate: string): MustVisitClosedNotice | null {
  if (!closed.length) return null;
  const multi = closed.some((c) => c.day != null);
  const [y, m, d] = tripDate.split("-").map(Number);
  const tripWeekday = ((new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7) + 1;
  return {
    title: closed.length === 1 ? "꼭 갈 곳이 휴무일이에요" : `꼭 갈 곳 ${closed.length}곳이 휴무일이에요`,
    items: closed.map((c) => {
      const wd = WEEKDAY_KO[c.weekday - 1];
      // P5 여러 날: 그 장소를 넣은 날 기준 "{d}일차 {M/D}({요일}) 휴무"(날짜 = trip_date + d − 1)
      if (c.day != null) {
        const t = new Date(Date.UTC(y, m - 1, d + c.day - 1));
        return `${c.name_ko} — ${c.day}일차 ${t.getUTCMonth() + 1}/${t.getUTCDate()}(${wd}) 휴무`;
      }
      return c.weekday === tripWeekday ? `${c.name_ko} — ${m}/${d}(${wd}) 휴무` : `${c.name_ko} — ${wd}요일 휴무`;
    }),
    detail: multi
      ? "루트에는 그대로 넣었어요. 그 날짜의 카드에서 [다른 곳으로 바꾸기]를 눌러 바꿀 수 있어요."
      : "루트에는 그대로 넣었어요. 바꾸려면 카드의 [다른 곳으로 바꾸기]를 눌러 주세요.",
  };
}

/** custom = 지도에서 고른 곳 줄(화면이 줄 끝에 출처 "Google Maps"를 붙인다, 결과.md 5절). */
export interface UnmatchedLine { text: string; custom: boolean }

/** 결과 안내 띠: 꼭 갈 곳을 찾지 못했을 때(요청 id가 없거나 문장의 이름이 우리 장소와 안 맞음, 지도에서 고른 곳이 도시 범위 밖). 비었으면 null.
 * customSent = 방금 보낸 custom_must_visit의 name(서버가 같은 글자를 unmatched에 돌려준다). 줄은 3개까지, 더 있으면 more(화면이 "외 N곳").
 * details = 아래 문장(우리 장소·문장 줄이 있으면 기존 문장, 지도에서 고른 곳 줄이 있으면 새 문장 — 최대 둘). */
export function mustVisitUnmatchedNotice(unmatched: readonly string[], customSent: readonly string[] = []): MustVisitUnmatchedNotice | null {
  if (!unmatched.length) return null;
  const sent = new Set(customSent);
  const all = unmatched.map((raw): UnmatchedLine => sent.has(raw)
    ? { text: `'${raw}' — 고른 도시에서 너무 멀어 넣지 못했어요`, custom: true }
    : { text: `'${raw}' — 등록된 장소에서 찾지 못했어요`, custom: false });
  const details: string[] = [];
  if (all.some((l) => !l.custom)) details.push("'꼭 갈 곳' 줄에서 장소 이름으로 찾아 고를 수 있어요.");
  if (all.some((l) => l.custom)) details.push("꼭 갈 곳 줄의 [지도에서 고르기]로 다른 곳을 고를 수 있어요.");
  return {
    title: unmatched.length === 1 ? "꼭 갈 곳을 찾지 못했어요" : `꼭 갈 곳 ${unmatched.length}곳을 찾지 못했어요`,
    items: all.slice(0, UNMATCHED_LINES),
    more: Math.max(0, unmatched.length - UNMATCHED_LINES),
    details,
  };
}
