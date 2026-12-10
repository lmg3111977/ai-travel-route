import type { MustVisitClosed } from "./contract";

const WEEKDAY_KO = "월화수목금토일"; // ISO 1=월 ~ 7=일
const UNMATCHED_LINES = 3; // 화면에 보이는 줄 수(넘으면 "외 N곳")

export interface MustVisitClosedNotice { title: string; items: string[]; detail: string }
export interface MustVisitUnmatchedNotice { title: string; items: string[]; more: number; detail: string }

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

/** 결과 안내 띠: 꼭 갈 곳을 찾지 못했을 때(요청 id가 없거나 문장의 이름이 우리 장소와 안 맞음). 비었으면 null.
 * 줄은 3개까지, 더 있으면 more(화면이 "외 N곳"). */
export function mustVisitUnmatchedNotice(unmatched: readonly string[]): MustVisitUnmatchedNotice | null {
  if (!unmatched.length) return null;
  return {
    title: unmatched.length === 1 ? "꼭 갈 곳을 찾지 못했어요" : `꼭 갈 곳 ${unmatched.length}곳을 찾지 못했어요`,
    items: unmatched.slice(0, UNMATCHED_LINES).map((raw) => `'${raw}' — 등록된 장소에서 찾지 못했어요`),
    more: Math.max(0, unmatched.length - UNMATCHED_LINES),
    detail: "'꼭 갈 곳' 줄에서 장소 이름으로 찾아 고를 수 있어요.",
  };
}
