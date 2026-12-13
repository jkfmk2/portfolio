import { defineConfig } from "vite";

// Preview the production build, always against the disposable test backend.
export default defineConfig({
  preview: {
    host: "127.0.0.1",
    port: 4174,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:5012",
        changeOrigin: true,
        // Represent the app's allowed local frontend origin through this test proxy.
        headers: { Origin: "http://localhost:5173" },
      },
    },
  },
});
