import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig({
  plugins: [vue()],
  server: { port: 5173, strictPort: true, fs: { allow: [".."] } }, // ../core 소스를 개발 서버가 읽도록
});
