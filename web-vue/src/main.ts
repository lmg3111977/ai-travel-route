import { createApp } from "vue";
import { CRASH_NOTICE, isOwnRejection, isOwnScriptError } from "@ai-travel/core";
import App from "./App.vue";

/** L2: 예상 못 한 오류 안내. Vue 화면이 깨져도 보이게 Vue 밖(body 맨 위)에 한 번만 만든다. 서버로는 보내지 않는다. */
function showCrash(err: unknown): void {
  console.error("예상 못 한 오류", err);
  if (document.getElementById("crash-banner")) return;
  const bar = document.createElement("div");
  bar.id = "crash-banner";
  bar.setAttribute("role", "alert");
  bar.style.cssText = "position:fixed;top:0;left:0;right:0;z-index:10000;display:flex;gap:12px;align-items:center;"
    + "justify-content:center;padding:10px 16px;background:#fce8e6;color:#a50e0e;font:14px system-ui,sans-serif;"
    + "box-shadow:0 1px 4px rgba(0,0,0,.2)";
  const text = document.createElement("span");
  text.textContent = CRASH_NOTICE;
  const reload = document.createElement("button");
  reload.textContent = "새로고침";
  reload.style.cssText = "padding:4px 12px;border:1px solid #a50e0e;border-radius:6px;background:#fff;color:#a50e0e;cursor:pointer";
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

const app = createApp(App);
app.config.errorHandler = (err, _instance, info) => showCrash({ err, info });
app.mount("#app");
