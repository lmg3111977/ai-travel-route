import { createApp } from "vue";
import { CRASH_NOTICE, addCfBeacon, color, font, isOwnRejection, isOwnScriptError } from "@ai-travel/core";
import "./tokens.css";
import App from "./App.vue";

/** L2: 예상 못 한 오류 안내. Vue 화면이 깨져도 보이게 Vue 밖(body 맨 위)에 한 번만 만든다. 서버로는 보내지 않는다. */
function showCrash(err: unknown): void {
  console.error("예상 못 한 오류", err);
  if (document.getElementById("crash-banner")) return;
  const bar = document.createElement("div");
  bar.id = "crash-banner";
  bar.setAttribute("role", "alert");
  bar.style.cssText = "position:fixed;top:0;left:0;right:0;z-index:10000;display:flex;gap:12px;align-items:center;"
    + `justify-content:center;padding:10px 16px;background:${color.err};color:${color.onDark};font:600 14px ${font.family};`
    + `box-shadow:0 1px 4px ${color.shadow}`; // 시안 v2 3번 오류 띠
  const text = document.createElement("span");
  text.textContent = CRASH_NOTICE;
  const reload = document.createElement("button");
  reload.textContent = "새로고침";
  reload.style.cssText = `min-height:44px;padding:0 16px;border:0;border-radius:8px;background:${color.bg};color:${color.err};`
    + "font:inherit;cursor:pointer";
  reload.onclick = () => location.reload();
  bar.append(text, reload);
  document.body.prepend(bar);
}

window.addEventListener("error", (e) => {
  if (isOwnScriptError(e, location.origin)) showCrash(e.error ?? e.message);
});
window.addEventListener("unhandledrejection", (e) => {
  if (isOwnRejection(e.reason, location.origin)) showCrash(e.reason);
});

// L7 방문 분석(D-061): 토큰(공개 값)이 있을 때만 Cloudflare Web Analytics 비콘을 넣는다(쿠키 없음, CSP는 public/_headers)
addCfBeacon(document, import.meta.env.VITE_CF_ANALYTICS_TOKEN);

const app = createApp(App);
app.config.errorHandler = (err, _instance, info) => showCrash({ err, info });
app.mount("#app");
