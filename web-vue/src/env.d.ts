interface ImportMetaEnv {
  readonly VITE_API_BASE_URL: string;
  readonly VITE_GOOGLE_MAPS_BROWSER_KEY: string;
  readonly VITE_GOOGLE_MAP_ID: string;
  readonly VITE_TURNSTILE_SITE_KEY: string;
}
interface ImportMeta {
  readonly env: ImportMetaEnv;
}
declare module "*.vue" {
  import type { DefineComponent } from "vue";
  const component: DefineComponent;
  export default component;
}
