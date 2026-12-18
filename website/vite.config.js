import { defineConfig } from "vite";

// Virgin 5. The dev server proxies /api/* to the Flask backend
// (backend/server.py, 127.0.0.1:5000 by default) so the browser never
// makes a cross-origin request in the normal development workflow --
// backend/web/app.py's CORS allowlist exists only as defense in depth
// for the case this proxy is bypassed (e.g. manual testing against the
// backend's own origin directly).
export default defineConfig({
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:5000",
        changeOrigin: false,
      },
    },
  },
  preview: {
    host: "127.0.0.1",
    port: 4173,
    strictPort: true,
    // Same reasoning as `server.proxy` above -- without this, the built
    // bundle's fetch('/api/...') calls would hit vite preview's own
    // static file server (no /api route) instead of the Flask backend,
    // making "verify the production build" unable to exercise anything
    // beyond "it compiles".
    proxy: {
      "/api": {
        target: "http://127.0.0.1:5000",
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: "dist",
  },
  test: {
    environment: "node",
    include: ["tests/**/*.test.js"],
  },
});
