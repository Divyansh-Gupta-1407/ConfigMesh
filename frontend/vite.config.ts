import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The browser sees one address for the page and the API. So the login cookie works, and the
// backend does not have to accept requests from other websites (CORS).
const proxy = { "/api": "http://127.0.0.1:8000" };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true, proxy },
  test: { environment: "jsdom", setupFiles: "tests/setup.ts", restoreMocks: true },
});
