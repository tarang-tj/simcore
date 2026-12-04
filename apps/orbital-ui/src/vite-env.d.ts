/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_PUBLISHED?: string; // "1" in a copy built by scripts/publish-pages.sh
  readonly VITE_EXPORTED?: string; // the day that copy's API answers were saved
}
