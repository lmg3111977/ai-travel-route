import type { RouteEvent, RouteRequest } from "./contract";

/** SSE 바이트 조각을 받아 완성된 이벤트마다 onEvent를 부른다. 이벤트 종류는 data 안의 type으로 구분한다. */
export function createSseParser(onEvent: (e: RouteEvent) => void) {
  let buf = "";
  return {
    feed(chunk: string) {
      buf += chunk.replace(/\r\n?/g, "\n");
      let end: number;
      while ((end = buf.indexOf("\n\n")) !== -1) {
        const block = buf.slice(0, end);
        buf = buf.slice(end + 2);
        const data = block
          .split("\n")
          .filter((l) => l.startsWith("data:"))
          .map((l) => l.slice(5).replace(/^ /, ""))
          .join("\n");
        if (data) onEvent(JSON.parse(data) as RouteEvent);
      }
    },
  };
}

export class HttpError extends Error {
  constructor(public status: number, public body: string) {
    super(`HTTP ${status}`);
  }
}

/** POST /api/routes 스트림을 끝까지 읽는다. 스트림이 거절되면(4xx·5xx) HttpError로 끝난다. */
export async function streamRoute(
  baseUrl: string,
  req: RouteRequest,
  onEvent: (e: RouteEvent) => void,
  opts: { fetch?: typeof fetch; signal?: AbortSignal } = {},
): Promise<void> {
  const doFetch = opts.fetch ?? fetch;
  const res = await doFetch(`${baseUrl.replace(/\/+$/, "")}/api/routes`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(req),
    signal: opts.signal,
  });
  if (!res.ok || !res.body) throw new HttpError(res.status, await res.text());
  let ended = false; // done·error 중 하나가 와야 정상 종료
  const parser = createSseParser((e) => {
    if (e.type === "done" || e.type === "error") ended = true;
    onEvent(e);
  });
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      parser.feed(value);
    }
  } finally {
    reader.cancel().catch(() => {}); // 해석 오류로 빠져나가도 연결을 닫는다
  }
  if (!ended) throw new StreamEndedError();
}

export class StreamEndedError extends Error {
  constructor() {
    super("stream ended before done");
  }
}
