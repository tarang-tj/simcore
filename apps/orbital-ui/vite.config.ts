import { defineConfig } from "vite";

// The page talks to the local API only. In development the API runs on its own port and is proxied.
// The bundle is written to site/ (the API serves that folder).
export default defineConfig({
  // a published copy lives under a project path (github.io/simcore/), so its files are found relative to the page
  base: process.env.VITE_PUBLISHED === "1" ? "./" : "/",
  build: { outDir: "site", emptyOutDir: true },
  server: { host: "127.0.0.1", proxy: { "/api": "http://127.0.0.1:8750" } },
});
