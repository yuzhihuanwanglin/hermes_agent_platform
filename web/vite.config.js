import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// 三个独立入口＋入口首页：管理员后台 /admin/、租户工作台 /tenant/、模型广场 /marketplace/、说明页 /。
export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      input: {
        root: "index.html",
        admin: "admin/index.html",
        tenant: "tenant/index.html",
        marketplace: "marketplace/index.html",
      },
      output: {
        // 三个入口各自的产物 admin-*.js／tenant-*.js／marketplace-*.js，公共部分（React＋共用组件与底层请求）单独成 shared-*.js
        chunkFileNames: "assets/shared-[hash].js",
      },
    },
  },
});
