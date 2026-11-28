import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Build output goes straight into the Python package so the API serves it.
export default defineConfig({
  plugins: [react()],
  base: "/",
  build: { outDir: "../jarvis/web_dist", emptyOutDir: true, sourcemap: false, chunkSizeWarningLimit: 800 },
  server: { proxy: { "/api": "http://127.0.0.1:8765", "/ws": { target: "ws://127.0.0.1:8765", ws: true } } },
});
