/** Cloudflare Turnstile 위젯(S5). 프레임워크 무관: Vue·React가 같은 함수를 쓴다(D-017).
 * 사이트 키는 공개 값(VITE_TURNSTILE_SITE_KEY). 토큰은 한 번만 쓸 수 있어 요청마다 위젯을 새로 그린다.
 * 개발용 공개 테스트 키: 1x00000000000000000000AA(항상 통과), 2x00000000000000000000AB(항상 실패). */
export const TURNSTILE_SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

interface TurnstileApi {
  render(el: HTMLElement, opts: Record<string, unknown>): string;
  remove(id: string): void;
  execute?(el: HTMLElement): void;
  reset?(id: string): void;
}

export interface TurnstileWidget {
  remove(): void;
  /** hidden 위젯의 검사를 지금 실행한다(결과는 onToken). 두 번째부터는 지난 토큰을 지우고(reset) 다시 실행한다. */
  execute(): void;
}

type Win = { turnstile?: TurnstileApi; document: Document };
let loading: Promise<TurnstileApi> | undefined;

function loadApi(win: Win): Promise<TurnstileApi> {
  if (win.turnstile) return Promise.resolve(win.turnstile);
  loading ??= new Promise((resolve, reject) => {
    const s = win.document.createElement("script");
    s.src = TURNSTILE_SCRIPT;
    s.async = true;
    const fail = (msg: string) => { loading = undefined; reject(new Error(msg)); }; // 다음 마운트에서 다시 시도
    s.onload = () => (win.turnstile ? resolve(win.turnstile) : fail("Turnstile을 불러오지 못했습니다"));
    s.onerror = () => fail("Turnstile 스크립트를 불러오지 못했습니다");
    win.document.head.appendChild(s);
  });
  return loading;
}

/** el에 위젯을 그린다. 통과하면 onToken(토큰), 만료·오류면 onToken(null).
 * hidden(D-054 ⑯ 메인 화면): 평소 숨기고 execute()를 부를 때 검사한다 — Cloudflare 문서의 execution "execute" +
 * appearance "interaction-only"(사람 확인이 필요할 때만 위젯이 보임). */
export async function renderTurnstile(
  el: HTMLElement, siteKey: string, onToken: (token: string | null) => void,
  win: Win = globalThis as unknown as Win, opts: { hidden?: boolean } = {},
): Promise<TurnstileWidget> {
  const api = await loadApi(win);
  const id = api.render(el, {
    sitekey: siteKey,
    ...(opts.hidden ? { execution: "execute", appearance: "interaction-only" } : {}),
    callback: (t: string) => onToken(t),
    "expired-callback": () => onToken(null),
    "error-callback": (code?: string) => { console.error("Turnstile 오류", code); onToken(null); },
    "timeout-callback": () => onToken(null), // 사람 확인 상자를 풀지 않고 시간이 지남(위젯은 스스로 새로 고침)
  });
  let ran = false;
  return {
    remove: () => api.remove(id),
    execute: () => {
      if (ran) api.reset?.(id);
      ran = true;
      if (!api.execute) throw new Error("Turnstile execute를 쓸 수 없습니다");
      api.execute(el);
    },
  };
}
