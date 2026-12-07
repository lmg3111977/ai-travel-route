import { describe, expect, it } from "vitest";
import { createSseParser, streamRoute, StreamEndedError } from "../src/sse-client";
import type { RouteEvent, RouteRequest } from "../src/contract";

const enc = new TextEncoder();

function collect() {
  const events: RouteEvent[] = [];
  return { events, parser: createSseParser((e) => events.push(e)) };
}

describe("createSseParser", () => {
  it("parses a complete event", () => {
    const { events, parser } = collect();
    parser.feed('event: accepted\ndata: {"type":"accepted","rec_id":"r1"}\n\n');
    expect(events).toEqual([{ type: "accepted", rec_id: "r1" }]);
  });

  it("joins an event split across chunks", () => {
    const { events, parser } = collect();
    parser.feed('event: stage\ndata: {"type":"st');
    expect(events).toEqual([]);
    parser.feed('age","name":"selecting"}\n');
    parser.feed("\n");
    expect(events).toEqual([{ type: "stage", name: "selecting" }]);
  });

  it("handles CRLF line endings and ignores keep-alive comments", () => {
    const { events, parser } = collect();
    parser.feed(': ping\r\n\r\ndata: {"type":"done","rec_id":"r1","fallback":false}\r\n\r\n');
    expect(events).toEqual([{ type: "done", rec_id: "r1", fallback: false }]);
  });

  it("concatenates multiple data lines with newlines", () => {
    const { events, parser } = collect();
    parser.feed('data: {"type":"error",\ndata: "code":"INTERNAL","hint":""}\n\n');
    expect(events).toEqual([{ type: "error", code: "INTERNAL", hint: "" }]);
  });
});

const REQ: RouteRequest = {
  duration: "full", start_point: "namba", budget: "mid",
  companion: "solo", themes: ["sight"], lesser_known: "mid",
};

function fakeFetch(status: number, chunks: string[]) {
  const calls: { url: string; init: RequestInit }[] = [];
  const fn = async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    const body = new ReadableStream<Uint8Array>({
      start(c) { chunks.forEach((s) => c.enqueue(enc.encode(s))); c.close(); },
    });
    return new Response(body, { status });
  };
  return { fn: fn as typeof fetch, calls };
}

describe("streamRoute", () => {
  it("POSTs JSON to /api/routes and delivers events in order", async () => {
    const { fn, calls } = fakeFetch(200, [
      'data: {"type":"accepted","rec_id":"r1"}\n\nda',
      'ta: {"type":"done","rec_id":"r1","fallback":false}\n\n',
    ]);
    const got: string[] = [];
    await streamRoute("https://api.example/", REQ, (e) => got.push(e.type), { fetch: fn });
    expect(got).toEqual(["accepted", "done"]);
    expect(calls[0].url).toBe("https://api.example/api/routes");
    expect(calls[0].init.method).toBe("POST");
    expect(JSON.parse(calls[0].init.body as string)).toEqual(REQ);
  });

  it("rejects when the stream ends without done or error", async () => {
    const { fn } = fakeFetch(200, ['data: {"type":"accepted","rec_id":"r1"}\n\n']);
    await expect(streamRoute("https://api.example", REQ, () => {}, { fetch: fn }))
      .rejects.toBeInstanceOf(StreamEndedError);
  });

  it("treats an error event as a normal end of stream", async () => {
    const { fn } = fakeFetch(200, ['data: {"type":"error","code":"INTERNAL","hint":""}\n\n']);
    const got: string[] = [];
    await streamRoute("https://api.example", REQ, (e) => got.push(e.type), { fetch: fn });
    expect(got).toEqual(["error"]);
  });

  it("rejects with the HTTP status when the stream is refused", async () => {
    const { fn } = fakeFetch(429, ['{"detail":"x"}']);
    await expect(streamRoute("https://api.example", REQ, () => {}, { fetch: fn }))
      .rejects.toMatchObject({ status: 429 });
  });

  it("rejects on a broken JSON event and still closes the connection", async () => {
    let cancelled = false;
    const body = new ReadableStream<Uint8Array>({
      start(c) { c.enqueue(enc.encode('data: {"type":"accepted","rec_id":"r1"}\n\ndata: {"type": oops\n\n')); },
      cancel() { cancelled = true; },
    });
    const fn = (async () => new Response(body, { status: 200 })) as unknown as typeof fetch;
    const got: string[] = [];
    await expect(streamRoute("https://api.example", REQ, (e) => got.push(e.type), { fetch: fn }))
      .rejects.toBeInstanceOf(SyntaxError);
    expect(got).toEqual(["accepted"]);   // 깨진 이벤트 앞의 이벤트는 전달됐다
    expect(cancelled).toBe(true);        // 해석 오류로 빠져나가도 연결을 닫는다
  });
});
