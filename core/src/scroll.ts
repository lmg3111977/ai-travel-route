/** 화면의 세로 구간(getBoundingClientRect의 top·bottom). */
export type VSpan = { top: number; bottom: number };

/**
 * 지도에서 고른 카드를 시간표 스크롤 칸 안에 보이게 할 최소 스크롤 양(scrollTop에 더할 값).
 * 다 보이면 0(사용자가 보던 자리를 지킴), 잘리면 잘린 쪽 끝이 칸 끝에서 margin 안쪽에 오는 만큼만 움직인다.
 * 카드가 칸보다 크면 위 끝(이름)에 맞춘다.
 */
export function minScrollDelta(view: VSpan, el: VSpan, margin = 8): number {
  if (el.top >= view.top && el.bottom <= view.bottom) return 0;
  const toTop = el.top - (view.top + margin);
  if (el.bottom - el.top > view.bottom - view.top - 2 * margin || el.top < view.top) return toTop;
  return el.bottom - (view.bottom - margin);
}
