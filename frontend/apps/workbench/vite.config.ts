import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [vue()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8765",
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules")) {
            if (id.includes("echarts") || id.includes("zrender")) return "vendor-echarts";
            if (id.includes("cytoscape")) return "vendor-cytoscape";
            if (id.includes("vue-draggable-plus") || id.includes("sortablejs")) {
              return "vendor-draggable";
            }
            if (id.includes("vue") || id.includes("pinia")) return "vendor-vue";
          }
          if (id.includes("packages/recap-renderer")) {
            return "recap-renderer";
          }
          return undefined;
        },
      },
    },
  },
});
