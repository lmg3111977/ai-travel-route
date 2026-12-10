interface ImportMetaEnv {
  readonly VITE_API_BASE_URL: string;
  readonly VITE_GOOGLE_MAPS_BROWSER_KEY: string;
  readonly VITE_GOOGLE_MAP_ID: string;
  readonly VITE_GOOGLE_PICKER_MAP_ID: string; // 지도에서 꼭 갈 곳 고르기 창 전용 Map ID(장소 아이콘이 보이는 스타일, 결과 지도의 VITE_GOOGLE_MAP_ID와 별도)
  readonly VITE_TURNSTILE_SITE_KEY: string;
  readonly VITE_CF_ANALYTICS_TOKEN: string; // L7 Cloudflare Web Analytics 사이트 토큰(공개 값, 비면 비콘 없음)
}
interface ImportMeta {
  readonly env: ImportMetaEnv;
}
declare module "*.vue" {
  import type { DefineComponent } from "vue";
  const component: DefineComponent;
  export default component;
}
