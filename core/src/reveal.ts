/** D-075: 서버는 탐색 뒤 장소를 한꺼번에 보내고, 대기 화면은 받은 장소를 루트 순서대로 시간 차를 두고 하나씩 띄운다.
 * 간격 [제안](설계/디자인/모션.md M1). 실제 결과를 늦추지 않으려고 결과 화면은 이 연출을 쓰지 않는다. */
export const REVEAL_INTERVAL_MS = 410;

export interface Reveal {
  /** 받은 장소 수가 바뀔 때마다 부른다. flush = 남은 것을 바로 모두(끝남·오류·움직임 줄이기). 줄면(새 요청) 그 수로 맞춘다. */
  update(total: number, flush?: boolean): void;
  stop(): void;
}

type Timers = { set: (fn: () => void, ms: number) => unknown; clear: (id: unknown) => void };
const realTimers: Timers = { set: (fn, ms) => setTimeout(fn, ms), clear: (id) => clearTimeout(id as ReturnType<typeof setTimeout>) };

/** 보일 개수를 onShow로 알린다. 하나 띄운 뒤 intervalMs 동안은 다음 것을 띄우지 않는다(처음 하나는 바로).
 * intervalMs ≤ 0이면 늘 바로 모두. */
export function createReveal(onShow: (shown: number) => void, intervalMs = REVEAL_INTERVAL_MS,
  timers: Timers = realTimers): Reveal {
  let shown = 0, total = 0;
  let timer: unknown = null;
  const set = (n: number) => { if (n !== shown) { shown = n; onShow(n); } };
  const cool = () => {
    timer = timers.set(() => {
      timer = null;
      if (shown < total) { set(shown + 1); cool(); }
    }, intervalMs);
  };
  const stop = () => { if (timer !== null) timers.clear(timer); timer = null; };
  return {
    update(n, flush = false) {
      total = n;
      if (flush || intervalMs <= 0 || n < shown) { stop(); set(n); return; }
      if (timer === null && shown < n) { set(shown + 1); cool(); }
    },
    stop,
  };
}
