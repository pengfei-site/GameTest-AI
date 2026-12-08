import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");

  // A generic VITE_API_PROXY_TARGET in .env.local used to pin every mode to
  // E2E. Select a mode-specific key instead, with safe per-mode defaults.
  let proxyTarget = "http://127.0.0.1:8000";
  if (mode === "e2e") {
    proxyTarget = env.VITE_API_PROXY_TARGET_E2E ?? "http://127.0.0.1:18000";
  } else {
    proxyTarget = env.VITE_API_PROXY_TARGET_DEV ?? "http://127.0.0.1:8000";
  }

  return {
    plugins: [react()],
    server: {
      proxy: {
        "/api/v1": {
          target: proxyTarget,
          changeOrigin: false,
        },
      },
    },
    test: {
      environment: "jsdom",
      environmentOptions: { jsdom: { url: "http://localhost" } },
      setupFiles: "./src/test-setup.ts",
      restoreMocks: true,
    },
  };
});
