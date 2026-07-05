/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_IDENTITY_URL?: string;
  readonly VITE_PLATFORM_URL?: string;
  readonly VITE_CAMERAS_URL?: string;
  readonly VITE_ZONES_URL?: string;
  readonly VITE_PROCESSING_URL?: string;
  readonly VITE_RUNTIME_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
