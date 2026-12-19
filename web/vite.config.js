import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Relative base works for local preview and GitHub Pages project sites.
// Set BASE_PATH=/live-conferences/ when a host needs an absolute subpath.
const base = process.env.BASE_PATH || "./";

export default defineConfig({
  plugins: [react()],
  base,
  server: {
    host: "0.0.0.0",
    port: 4173,
  },
  preview: {
    host: "0.0.0.0",
    port: 4173,
  },
});
