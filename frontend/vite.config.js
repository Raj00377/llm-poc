import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig(({ mode }) => {
  // Load env file based on `mode` in the current working directory.
  const env = loadEnv(mode, process.cwd(), "");
  const apiPrefix = env.VITE_API_PREFIX || "/llm-poc-api";

  return {
    base: env.VITE_BASE_PATH || "/", // <-- Reads VITE_BASE_PATH from .env
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: {
        "@": "/src",
      },
    },
    server: {
      host: env.VITE_DEV_HOST || "0.0.0.0",
      port: Number(env.VITE_DEV_PORT) || 5173,
      proxy: {
        [apiPrefix]: {
          target: env.VITE_API_PROXY_TARGET || "http://backend:8000",
          changeOrigin: true,
          secure: true,
        },
      },
    },
  };
});
