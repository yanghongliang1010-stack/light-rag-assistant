/**
 * QA Core 模块说明：frontend/vite.config.js
 * 模块职责：定义前端构建、静态产物和本地开发代理配置。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
import { fileURLToPath, URL } from "node:url";

import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

// 源码在 frontend/，构建产物直接落到后端静态目录 backend/app/static/：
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
    outDir: "../backend/app/static",
    emptyOutDir: true,
    assetsDir: "assets",
    sourcemap: false,
    target: "es2022",
    rollupOptions: {
      output: {
        manualChunks(id) {
          if(id.includes('node_modules/echarts/')||id.includes('node_modules/zrender/'))return 'charts';
          if(id.includes('node_modules/@phosphor-icons/'))return 'icons';
        },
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
      "/api": process.env.QA_CORE_API_PROXY || "http://127.0.0.1:8011",
    },
  },
});
