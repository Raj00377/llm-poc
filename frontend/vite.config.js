import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@":  "/src",
    },
  },
  server: {
    host: "0.0.0.0", // required for Docker
    port: 5173,
    
    proxy: {
      "/llm-poc-api": {
        target: "http://backend:8000", // IF USING LOCAL DOCKER "backend" = docker-compose service name
        // target: "https://eli-dev.throughput.ai", // IF USING ELI-DEV
        changeOrigin: true,
        secure: true,
      },
    },
  },
});
