/**
 * 디자인 토큰 원본(V4, D-048 방향 A+C). 값은 시안 `설계/시안/v2_전체화면.html` :root에서 시작했다.
 * 정적 지도 SVG·라이브 지도(구글 JS)는 CSS 변수를 못 읽어서 원본을 여기 둔다.
 * web-vue `src/tokens.css`는 같은 값의 CSS 변수이고, core 테스트가 둘이 같은지 확인한다(`cssVars`).
 */
export const color = {
  ink: "#18212b", // 본문 글자·주 버튼·출발 표시
  muted: "#5a6573", // 보조 글자
  line: "#d5dce3", // 구분선
  lineStrong: "#9aa5b1", // 입력 테두리
  lineInput: "#848f9b", // D-059 ⑥ 메인 입력칸·선택 상자 테두리(흰 바탕 3.29:1, surface 3.01:1 — WCAG 1.4.11)
  bg: "#ffffff",
  surface: "#f3f5f7", // 보조 버튼·호버 배경
  onDark: "#ffffff", // 진한 배경 위 글자
  route: "#1d5fbf", // 강조색(하나): 경로선(도보)·번호 핀·링크·포커스
  routeSoft: "#e4edf9", // 선택·바뀐 장소 배경
  routeInk: "#123f80", // 옅은 파랑 위 진한 파랑 글자
  est: "#c9661a", // 전철 추정 구간 선(D-044 주황)
  estText: "#8f4410", // 추정 글자
  pick: "#a23bc4", // 고른 지도 핀 테두리(민규 2026-12-10, 보라)
  // P5 [전체] 탭 날짜별 색(1일차는 route). 흰 바탕 4.5:1 이상·mapBg 3:1 이상, route·est·pick·서로 구분(색각 이상 대비는 글자 "{d}일차"가 함께 전함)
  day2: "#0f766e", day3: "#9d174d", day4: "#4d7c0f", day5: "#854d0e", day6: "#b91c1c", day7: "#64748b",
  sight: "#1e5b31", sightBg: "#e2f0e6", // 테마 스티커(D-003): 관광지
  food: "#8a2e14", foodBg: "#fbe5de", // 맛집
  cafe: "#5e3d1c", cafeBg: "#efe6da", // 카페
  warn: "#6b4e00", warnBg: "#fff1c2", // 경고 태그(영업시간 미확인 등)
  warnBand: "#7a5a00", // 한도 안내 띠
  err: "#b3261e", errBg: "#fbeceb", // 오류
  disabledBg: "#e6ebef", // 비활성 버튼·회색 자리 표시
  mapBg: "#eef2f5", // 지도 바탕(이미지 밖으로 드러난 곳)
  scrim: "rgba(255, 255, 255, 0.9)", // 지도 위 안내 글 바탕
  shadow: "rgba(24, 33, 43, 0.25)", // 지도 위 버튼 그림자
} as const;
export type ColorName = keyof typeof color;

export const font = {
  family: 'system-ui, -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", sans-serif', // 웹폰트 없음
} as const;

/** 글자 크기 단계(px). 이 밖의 크기는 쓰지 않는다. */
export const fontSize = { xs: "12px", sm: "13px", md: "14px", base: "15px", lg: "16px", xl: "18px", xxl: "22px", display: "28px" } as const; // display = 첫 화면 제목 하나(D-059 ⑥)
export const space = { xxs: "2px", xs: "4px", sm: "8px", md: "12px", lg: "16px", xl: "20px", xxl: "24px" } as const;
export const radius = { sm: "4px", md: "8px", lg: "12px", pill: "999px" } as const;
/** 고정 크기: 터치 영역 44px, 데스크톱 시간표 칸 400px, 타임라인 시각 칸·노선 칸, 메인·대기 가운데 열 640px(D-059 ⑥),
 * 결과 지도 무대의 비워 둔 자리 — 오른쪽 세로 칸 300px(광고 300×600·300×250)·아래 띠 90px(728×90)(D-078). */
export const size = { touch: "44px", panel: "400px", rail: "32px", line: "4px", col: "640px", adSide: "300px", adBanner: "90px" } as const;
/** 움직임(M4): 카드·지도 번호·위치 초기화로 정적 지도 시점이 바뀔 때. 손으로 끌기·휠·핀치는 즉시. 800ms linear(상세 지도와 같은 일정 속도, 민규 2026-12-10)는 [제안]. */
/** 보정 값 날아가기(M8)·배너 접힘(M9): fly = 패널→구간 줄 칩 이동, settle = 값 교차·높이 접힘, flyEasing = 이동 곡선(튕김 없음). 값은 [제안]. */
export const motion = { focus: "800ms", easing: "linear", fly: "600ms", settle: "240ms", flyEasing: "cubic-bezier(0.2, 0, 0, 1)" } as const;

const GROUPS = { color, font, "font-size": fontSize, space, radius, size, motion } as const;
const kebab = (s: string) => s.replace(/([a-z])(\d)/g, "$1-$2").replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

/** 날짜별 색(P5): 1일차 = route(파랑), 2~7일차 = day2~day7. 7일을 넘으면 처음부터 돈다(계약은 7일까지). */
const DAY_COLORS = [color.route, color.day2, color.day3, color.day4, color.day5, color.day6, color.day7] as const;
export const dayColor = (day: number): string => DAY_COLORS[(((day - 1) % 7) + 7) % 7];

/** CSS 변수 이름 → 값(`--color-route-soft`, `--space-md` …). web-vue tokens.css가 이것과 같아야 한다. */
export function cssVars(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [group, values] of Object.entries(GROUPS)) {
    for (const [k, v] of Object.entries(values)) out[`--${group}-${kebab(k)}`] = v;
  }
  return out;
}

/** 화면에서 실제로 쓰는 글자색·배경 짝. 모두 WCAG AA 4.5:1 이상이어야 한다(테스트). */
export const TEXT_PAIRS: { text: ColorName; bg: ColorName; use: string }[] = [
  { text: "ink", bg: "bg", use: "본문" },
  { text: "ink", bg: "surface", use: "보조 버튼" },
  { text: "ink", bg: "routeSoft", use: "선택한 카드" },
  { text: "ink", bg: "mapBg", use: "지도 안내" },
  { text: "muted", bg: "bg", use: "보조 글자" },
  { text: "muted", bg: "surface", use: "호버한 카드 보조 글자" },
  { text: "muted", bg: "routeSoft", use: "선택한 카드 보조 글자" },
  { text: "muted", bg: "disabledBg", use: "비활성 버튼" },
  { text: "route", bg: "bg", use: "링크·번호" },
  { text: "route", bg: "routeSoft", use: "선택한 카드 링크" },
  { text: "route", bg: "surface", use: "호버한 카드 링크" },
  { text: "routeInk", bg: "routeSoft", use: "옅은 파랑 위 글자" },
  { text: "onDark", bg: "route", use: "안내 띠·채운 번호(고른 지도 핀)" },
  { text: "onDark", bg: "ink", use: "주 버튼·출발" },
  { text: "onDark", bg: "routeInk", use: "주 버튼 호버" },
  { text: "ink", bg: "disabledBg", use: "보조 버튼 호버" },
  { text: "estText", bg: "bg", use: "추정 구간 글자" },
  { text: "estText", bg: "routeSoft", use: "선택한 추정 구간 글자" },
  { text: "estText", bg: "surface", use: "호버한 추정 구간 글자" },
  { text: "sight", bg: "sightBg", use: "관광지 스티커" },
  { text: "food", bg: "foodBg", use: "맛집 스티커" },
  { text: "cafe", bg: "cafeBg", use: "카페 스티커" },
  { text: "warn", bg: "warnBg", use: "경고 태그" },
  { text: "onDark", bg: "warnBand", use: "한도 안내 띠" },
  { text: "err", bg: "bg", use: "오류 글자" },
  { text: "err", bg: "errBg", use: "오류 바탕 글자" },
  { text: "onDark", bg: "err", use: "오류 띠" },
];

function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const s = c / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
}

/** WCAG 2 대비(#rrggbb 두 색). */
export function contrastRatio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
