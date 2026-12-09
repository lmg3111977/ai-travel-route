import { defineConfig, loadEnv } from "vite";
import vue from "@vitejs/plugin-vue";
import { fileURLToPath } from "node:url";
import { mockApiPlugin } from "./mock/plugin.ts";

const MOCK_MAP_KEY = "mock-placeholder"; // 목업 자리표시 지도용(구글로 가지 않음)

export default defineConfig(({ command, mode }) => {
  if (mode !== "mock") {
    return {
      plugins: [vue()],
      server: { port: 5173, strictPort: true, fs: { allow: [".", "../core"] } }, // ../core 소스만 개발 서버가 읽도록
    };
  }
  // 목업은 개발 서버 전용: 배포 빌드에 섞이지 않게 mock 모드 빌드는 막는다
  if (command === "build") throw new Error("mock 모드는 빌드하지 않습니다(npm run mock = 개발 서버 전용)");
  // 목업 사이트(npm run mock): 가짜 API를 같은 개발 서버가 답한다. 이미 있는 환경변수가 .env보다 우선이라 여기서 덮는다.
  // 지도 키는 값이 있는지만 본다. 있으면 진짜 지도(무료 구간), 없으면 자리표시 그림·상세 지도 없음.
  // 설정 파일이 바뀌어 서버가 다시 시작하면 process.env에 아래에서 넣은 자리표시 값이 남아 있으니 그것은 없음으로 본다
  const key = loadEnv(mode, fileURLToPath(new URL(".", import.meta.url))).VITE_GOOGLE_MAPS_BROWSER_KEY;
  const hasMapKey = Boolean(key) && key !== MOCK_MAP_KEY;
  Object.assign(process.env, {
    VITE_API_BASE_URL: "/", // 같은 서버의 /api/*
    VITE_TURNSTILE_SITE_KEY: "", // 위젯 없이 보냄(목업은 검사 안 함)
    VITE_CF_ANALYTICS_TOKEN: "", // 방문 분석 비콘 안 넣음
    ...(hasMapKey ? {} : { VITE_GOOGLE_MAPS_BROWSER_KEY: MOCK_MAP_KEY, VITE_GOOGLE_MAP_ID: "" }),
  });
  return {
    plugins: [vue(), mockApiPlugin({ placeholderMap: !hasMapKey })],
    // 구글 브라우저 키가 localhost:5173은 허용하고 5180은 거절해서(2026-12-09 확인) 같은 포트. npm run dev와는 Vite가 동시 실행을 막음
    server: { port: 5173, strictPort: true, fs: { allow: [".", "../core"] } },
  };
});
