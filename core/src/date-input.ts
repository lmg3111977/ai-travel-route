/** '다른 날짜' 연·월·일 세 칸(설계/디자인/screens/메인.md 3절 "다른 날짜 칸"). 화면과 무관한 계산만 둔다.
 * 칸에 글자 수 제한(maxlength)을 걸지 않는다: 한 번에 여러 숫자가 들어오면(빠른 입력·자동 채움) 넘친 숫자를 버리기 때문. */
export type DateSegs = [string, string, string];
export const SEG_LEN = [4, 2, 2] as const;

/** 칸 k의 내용 전체(digits, 방금 친 숫자 포함)를 칸 k를 비운 뒤 다시 채우고, 넘친 숫자는 뒤 칸에 이어 붙인다. 월 첫 숫자 2~9·일 첫 숫자 4~9는 0을 붙여 끝낸다.
 * focus = 초점을 둘 칸(같은 입력 안에서 바로 옮긴다). */
export function flowDigits(values: DateSegs, k: number, digits: string): { values: DateSegs; focus: number } {
  const out = [...values] as DateSegs;
  out[k] = "";
  let rest = digits.replace(/\D/g, "");
  let i = k;
  while (i < 3) {
    let cur = out[i];
    let added = false;
    while (rest && cur.length < SEG_LEN[i]) {
      const c = rest[0];
      rest = rest.slice(1);
      cur += c;
      added = true;
      if (cur.length === 1 && ((i === 1 && +c >= 2) || (i === 2 && +c >= 4))) cur = "0" + c;
    }
    out[i] = cur;
    if (cur.length === SEG_LEN[i] && i < 2 && (rest || added)) i++;
    else break;
  }
  return { values: out, focus: i };
}

/** 구분자(- . / 띄어쓰기)를 쳤을 때: 한 자리 월·일에 0을 붙인다. */
export const padSegment = (v: string, k: number) => (k > 0 && v.length === 1 ? "0" + v : v);

/** 붙여넣기 "2026-12-10"·"2026.12.10"·"2026 12 10"·숫자만 "20261210"(5~8자리, 자동 넘김 규칙 그대로). 아니면 null. */
export function parseDateText(text: string): DateSegs | null {
  const t = text.trim();
  const parts = t.match(/^(\d{4})\D(\d{1,2})\D(\d{1,2})$/);
  if (parts) return [parts[1], parts[2].padStart(2, "0"), parts[3].padStart(2, "0")];
  if (!/^\d{5,8}$/.test(t)) return null;
  return flowDigits(["", "", ""], 0, t).values;
}

/** 세 칸이 다 차면 검사한다. 덜 찼으면 {}. min·max는 YYYY-MM-DD(일본 시간, conditions.ts minTripDate·maxTripDate).
 * bad = 문제 칸(없는 날짜: 월이 1~12 밖이면 월 칸 아니면 일 칸, 범위 밖: 연도 칸). */
export function checkDate([y, m, d]: DateSegs, min: string, max: string): { date?: string; error?: string; bad?: number } {
  if (y.length < 4 || m.length < 2 || d.length < 2) return {};
  const Y = +y, M = +m, D = +d;
  const dt = new Date(Date.UTC(Y, M - 1, D));
  if (M < 1 || M > 12 || dt.getUTCMonth() !== M - 1 || dt.getUTCDate() !== D) {
    return { error: "없는 날짜예요. 월과 일을 확인해 주세요.", bad: M < 1 || M > 12 ? 1 : 2 };
  }
  const date = `${y}-${m}-${d}`;
  if (date < min || date > max) return { error: `${min}부터 ${max}까지 고를 수 있어요.`, bad: 0 };
  return { date };
}

const SEG_NAMES = ["연도", "월", "일"];

/** [루트 만들기] 때 검사(screens/메인.md 3절 "제출 때 검사"). 세 칸이 모두 비면 null(그 전 날짜로 보냄).
 * 한 자리 월·일은 0을 붙여 찬 것으로 본다(values). bad = aria-invalid를 붙일 칸(앞에서부터, 첫 칸에 초점). */
export function submitDate(segs: DateSegs, min: string, max: string):
  { values: DateSegs; date?: string; error?: string; bad: number[] } | null {
  if (segs.every((v) => !v)) return null;
  const values = segs.map((v, k) => padSegment(v, k)) as DateSegs;
  const bad = [0, 1, 2].filter((k) => values[k].length < SEG_LEN[k]);
  if (bad.length) {
    const last = bad[bad.length - 1];
    const error = values[0] && bad[0] === 0 ? "연도는 4자리로 입력해 주세요."
      : `${bad.map((k) => SEG_NAMES[k]).join("·")}${last === 0 ? "를" : "을"} 입력해 주세요.`;
    return { values, error, bad };
  }
  const r = checkDate(values, min, max);
  return r.date ? { values, date: r.date, bad: [] } : { values, error: r.error, bad: [r.bad!] };
}
