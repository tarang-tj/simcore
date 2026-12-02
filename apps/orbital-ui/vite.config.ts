import { defineConfig } from "vite";

// The page talks to the local API only. In development the API runs on its own port and is proxied.
// The bundle is written to site/ (the API serves that folder).
export default defineConfig({
  build: { outDir: "site", emptyOutDir: true },
  server: { host: "127.0.0.1", proxy: { "/api": "http://127.0.0.1:8750" } },
});
