/**
 * 추천 범위 권역 목록 — 메인 화면 "추천 범위" 일본 지도(web-vue CoverageMap)가 이것만 그린다.
 * 범위를 바꿀 때는 여기 `included`만 고친다(그림의 칠한 곳과 글이 함께 바뀜).
 * 기준: 장소 데이터가 들어간 권역만 칠한다(민규 2026-12-09 "간사이만 칠하기", 앞선 "확정 권역 전부"를 바꿈). 데이터를 넣은 권역은 included만 켠다. 권역은 딥리서치 `일본 전국 지역 묶음` 보고서의 8권역.
 * D-072 ①: 근교 장소 데이터를 넣기 전에는 근교 도시 이름을 화면에 쓰지 않으므로 권역 이름만 둔다(도시 칸 없음).
 */
export interface CoverageRegion {
  /** 지도 SVG의 영역 id와 같다. */
  id: string;
  nameKo: string;
  included: boolean;
}

/** 북→남 순서(지도 읽는 순서). */
export const COVERAGE_REGIONS: readonly CoverageRegion[] = [
  { id: "hokkaido", nameKo: "홋카이도", included: false },
  { id: "tohoku", nameKo: "도호쿠", included: false },
  { id: "kanto", nameKo: "간토", included: false },
  { id: "chubu", nameKo: "주부", included: false },
  { id: "kansai", nameKo: "간사이", included: true },
  { id: "chugoku-shikoku", nameKo: "주고쿠·시코쿠", included: false },
  { id: "kyushu", nameKo: "규슈", included: false },
  { id: "okinawa", nameKo: "오키나와", included: false },
];

/** 요약 문구의 앞에 둘 권역(서비스가 처음 시작한 오사카가 있는 곳). */
const LEAD = "kansai";

/** "추천 범위: 간사이 등 8개 권역" · 하나면 "추천 범위: 간사이" · 없으면 "추천 범위: 준비 중". */
export function coverageSummary(list: readonly CoverageRegion[] = COVERAGE_REGIONS): string {
  const inc = list.filter((r) => r.included);
  if (inc.length === 0) return "추천 범위: 준비 중";
  const lead = inc.find((r) => r.id === LEAD) ?? inc[0];
  return inc.length === 1 ? `추천 범위: ${lead.nameKo}` : `추천 범위: ${lead.nameKo} 등 ${inc.length}개 권역`;
}

/** 그림과 같은 내용을 글로(화면 읽기·색 구분 어려운 사람용). */
export function coverageDetail(list: readonly CoverageRegion[] = COVERAGE_REGIONS): string {
  const names = (inc: boolean) => list.filter((r) => r.included === inc).map((r) => r.nameKo).join(", ");
  const yes = names(true);
  const no = names(false);
  if (!yes) return "추천 범위가 아직 없어요.";
  return no ? `추천 범위: ${yes}. 범위 밖: ${no}.` : `추천 범위: ${yes}.`;
}
