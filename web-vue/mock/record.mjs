// 목업 사이트용 녹화본(mock/recordings.json)을 다시 만든다. 로컬 가짜 백엔드(`--env-file` 없이 띄운 uvicorn,
// fixture 장소·가짜 LLM·가짜 구글 = Claude·구글 호출 0)에만 요청한다. 8회라 백엔드 IP 한도(시간당 10회) 안이다.
// 실행(web-vue에서): node mock/record.mjs [백엔드 주소, 기본 http://localhost:8000]
import { writeFileSync } from "node:fs";

const base = (process.argv[2] ?? "http://localhost:8000").replace(/\/+$/, "");
if (!/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(base)) throw new Error("로컬 가짜 백엔드 주소만 받습니다");

const VARIANTS = [
  { themes: ["sight", "food", "cafe"], seed: 11 }, // fixture 36곳이라 반나절·우메다는 테마 2개면 후보 부족
  { themes: ["sight", "cafe", "food"], seed: 22, lesser_known: "high" },
];

async function record(req) {
  const res = await fetch(`${base}/api/routes`, {
    method: "POST", headers: { "Content-Type": "application/json", Accept: "text/event-stream" }, body: JSON.stringify(req),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status} ${await res.text()}`);
  const text = (await res.text()).replace(/\r\n?/g, "\n");
  const events = text.split("\n\n").map((b) => b.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trim()).join("\n"))
    .filter(Boolean).map((d) => JSON.parse(d));
  if (events.at(-1)?.type !== "done") throw new Error(`done으로 끝나지 않음: ${events.at(-1)?.type}`);
  // rec_id는 목업이 요청마다 새로 붙이므로 녹화본에는 남기지 않는다
  return events.map((e) => ("rec_id" in e ? { ...e, rec_id: "" } : e));
}

const cities = await (await fetch(`${base}/api/cities`)).json();
const routes = [];
for (const duration of ["full", "half"]) for (const start_point of ["namba", "umeda"]) for (const v of VARIANTS) {
  const req = { duration, start_point, budget: "mid", companion: null, lesser_known: "mid", note: null, ...v };
  routes.push({ duration, start_point, events: await record(req) });
  console.log(`${duration}/${start_point}/seed ${v.seed}: ${routes.at(-1).events.length}개 이벤트`);
}
writeFileSync(new URL("./recordings.json", import.meta.url), JSON.stringify({ cities, routes }, null, 1) + "\n");
console.log(`녹화본 ${routes.length}개 저장`);
