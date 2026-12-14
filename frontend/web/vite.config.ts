/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vite";

// 127.0.0.1, not "localhost": Node may try IPv6 first, where Django does not listen.
const API = `http://127.0.0.1:${process.env.FX_API_PORT ?? "8000"}`;

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    port: Number(process.env.FX_WEB_PORT ?? "5173"),
    strictPort: true,
    // Local API (Django) — avoids CORS in development. Production serves both behind Front Door.
    proxy: {
      "/api": API,
      "/health": API,
      // The local demo's own sign-in (backend/localdemo); the normal development server has none.
      ...(mode === "localdemo" ? { "/localdemo": API } : {}),
    },
  },
  build: {
    sourcemap: true,
    target: "es2022",
    rollupOptions: {
      output: {
        // Long-lived vendor chunks: they change rarely, so browsers keep them cached across releases.
        manualChunks(id: string) {
          if (!id.includes("node_modules")) return undefined;
          if (id.includes("@azure/msal")) return "vendor-auth";
          if (id.includes("@mui") || id.includes("@emotion")) return "vendor-ui";
          if (id.includes("react")) return "vendor-react";
          return "vendor";
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    testTimeout: 30_000,
  },
}));
