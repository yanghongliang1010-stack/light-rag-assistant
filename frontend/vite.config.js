import { fileURLToPath, URL } from "node:url";

import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

// 源码在 frontend/，构建产物直接落到后端静态目录 app/static/：
// 运行时不需要 Node，保持“低配 Mac 直接跑”的部署约定。
export default defineConfig({
  base: "/static/",
  plugins: [vue()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  build: {
    outDir: "../app/static",
    emptyOutDir: true,
    assetsDir: "assets",
    sourcemap: false,
    target: "es2022",
    rollupOptions: {
      output: {
        // 稳定的资源命名便于 CDN/缓存策略与人工核对。
        entryFileNames: "assets/app.[hash].js",
        chunkFileNames: "assets/[name].[hash].js",
        assetFileNames: "assets/[name].[hash][extname]",
      },
    },
  },
  server: {
    port: 5273,
    proxy: {
      "/api": "http://127.0.0.1:8011",
    },
  },
});
