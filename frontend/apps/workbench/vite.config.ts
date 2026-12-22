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
    // Loaded from this computer, so the component library may ship as one file.
    chunkSizeWarningLimit: 1_100,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules")) {
            // pnpm repeats peer names in its folder names, so only the package itself counts.
            const pkg = id.slice(id.lastIndexOf("node_modules/") + "node_modules/".length);
            // tslib belongs with zrender, or the two chunks would import each other.
            if (/^(zrender|tslib)\//.test(pkg)) return "vendor-zrender";
            if (pkg.startsWith("echarts/")) return "vendor-echarts";
            if (pkg.startsWith("cytoscape")) return "vendor-cytoscape";
            if (/^(vue-draggable-plus|sortablejs)\//.test(pkg)) return "vendor-draggable";
            if (/^(vue|@vue|vue-router|pinia|vue-demi|@tanstack)\//.test(pkg)) return "vendor-vue";
            return "vendor-element";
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
