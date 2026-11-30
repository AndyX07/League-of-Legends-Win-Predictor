import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// npm run dev:   serves the UI on http://localhost:5173 with hot reload and forwards /api to the
//                Python overlay (python -m lolpred.overlay ...) running on :4317.
// npm run build: writes the finished app into the Python package, which serves it on :4317.
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "../lolpred/web/dist", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:4317" } },
});
