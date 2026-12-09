// 목업 사이트(npm run mock) 전용 Vite 플러그인. 개발 서버에만 붙고(apply: "serve") vite.config가 mock 모드일 때만 넣는다.
// /api/*를 녹화 응답으로 대신 답해 백엔드·한도·Turnstile·Claude·구글 Places·Routes를 거치지 않는다.
// 지도 키가 없으면 정적 지도 주소를 이 서버의 자리표시 그림으로 바꿔 구글 호출도 0이 된다.
import type { IncomingMessage, ServerResponse } from "node:http";
import type { Plugin } from "vite";
import { createMockApi } from "./api.ts";

const GOOGLE_STATIC = "https://maps.googleapis.com/maps/api/staticmap?";
const PLACEHOLDER = "/__mock/staticmap";
// 장소 검색어 글자 수 상한(core PLACE_QUERY_MAX와 같게). 이 파일은 vite 설정에서 Node가 바로 읽어 core를 값으로 가져올 수 없다
const PLACE_QUERY_MAX = 50;
const STEP_MS = 300; // 이벤트 사이 간격(대기 화면이 보이게)

const BADGE_STYLE = "position:fixed;top:6px;left:6px;z-index:2147483647;pointer-events:none;padding:2px 8px;border-radius:999px;"
  + "background:rgba(17,24,39,.72);color:#fff;font:600 11px/1.6 system-ui,sans-serif";

const MAP_SVG = `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="640" viewBox="0 0 640 640">
<defs><pattern id="g" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#d6dde6" stroke-width="1"/></pattern></defs>
<rect width="640" height="640" fill="#eef2f6"/><rect width="640" height="640" fill="url(#g)"/>
<text x="320" y="36" text-anchor="middle" font-family="system-ui,sans-serif" font-size="18" font-weight="700" fill="#8a97a8">목업 지도 · 구글 지도 아님</text>
</svg>`;

export function mockApiPlugin(opts: { placeholderMap: boolean }): Plugin {
  const api = createMockApi();
  return {
    name: "ai-travel-mock",
    apply: "serve",
    transform(code, id) {
      if (!opts.placeholderMap || !id.replace(/\\/g, "/").endsWith("/core/src/static-map.ts")) return;
      // 주소가 바뀌어 못 찾으면 멈춘다(조용히 지나가면 가짜 키로 구글을 부르게 됨)
      if (!code.includes(GOOGLE_STATIC)) throw new Error("목업: core/src/static-map.ts에서 정적 지도 주소를 찾지 못함");
      return code.replace(GOOGLE_STATIC, `${PLACEHOLDER}?`);
    },
    transformIndexHtml: () => [{ tag: "div", injectTo: "body-prepend", attrs: { "data-testid": "mock-badge", style: BADGE_STYLE },
      children: "목업 화면 · 가짜 응답" }],
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        handle(api, req, res).then((done) => { if (!done) next(); }, (e: unknown) => {
          server.config.logger.error(`목업 API 오류: ${String(e)}`);
          if (!res.headersSent) json(res, 500, { type: "error", code: "INTERNAL", hint: "목업 오류" });
          else res.end();
        });
      });
    },
  };
}

async function handle(api: ReturnType<typeof createMockApi>, req: IncomingMessage, res: ServerResponse): Promise<boolean> {
  const path = (req.url ?? "").split("?")[0];
  if (path === PLACEHOLDER) {
    res.writeHead(200, { "Content-Type": "image/svg+xml", "Cache-Control": "no-store" });
    res.end(MAP_SVG);
    return true;
  }
  if (!path.startsWith("/api/")) return false;
  const route = `${req.method} ${path}`;
  if (route === "GET /api/cities") json(res, 200, api.cities());
  else if (route === "GET /api/places/search") searchPlaces(api, req, res);
  else if (route === "POST /api/routes") await stream(res, api.routeEvents(await body(req)));
  else if (route === "POST /api/routes/replace") json(res, 200, api.replace(await body(req)));
  else if (route === "POST /api/feedback") { await body(req); res.writeHead(204).end(); }
  else json(res, 404, { type: "error", code: "INVALID_REQUEST", hint: `목업에 없는 주소: ${route}` });
  return true;
}

/** 실제 서버처럼: q가 비거나 50자(PLACE_QUERY_MAX)를 넘으면 422, limit은 1~10(기본 8). */
function searchPlaces(api: ReturnType<typeof createMockApi>, req: IncomingMessage, res: ServerResponse) {
  const params = new URL(req.url ?? "", "http://mock").searchParams;
  const q = params.get("q") ?? "";
  const limit = Number(params.get("limit") ?? 8);
  if (!q.trim() || q.length > PLACE_QUERY_MAX || !Number.isInteger(limit) || limit < 1 || limit > 10) {
    json(res, 422, { type: "error", code: "INVALID_REQUEST", hint: "검색어를 확인해 주세요" });
    return;
  }
  json(res, 200, api.searchPlaces(params.get("city") ?? "osaka", q, limit));
}

async function body(req: IncomingMessage) {
  const chunks: Buffer[] = [];
  for await (const c of req) chunks.push(c as Buffer);
  return JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
}

function json(res: ServerResponse, status: number, data: unknown) {
  res.writeHead(status, { "Content-Type": "application/json; charset=utf-8" });
  res.end(JSON.stringify(data));
}

async function stream(res: ServerResponse, events: unknown[]) {
  let closed = false;
  res.on("close", () => { closed = true; }); // [조건 바꾸기] 등으로 끊으면 남은 이벤트를 버린다
  res.writeHead(200, { "Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-cache", Connection: "keep-alive" });
  for (const e of events) {
    if (closed) return;
    res.write(`data: ${JSON.stringify(e)}\n\n`);
    await new Promise((r) => setTimeout(r, STEP_MS));
  }
  res.end();
}
