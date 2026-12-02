// Vite builds the interface into the Python package, where the API serves it. The
// build output is committed, so that the dashboard runs without Node.js; Node is only
// needed to change the interface (npm install, npm run build, npm test).
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: "/",
  build: {
    outDir: "../usb_dashboard/api/web_ui",
    emptyOutDir: true,
  },
  // During development ("npm run dev"), the API runs on this computer and the page
  // reaches it through the same origin.
  server: {
    proxy: {
      "^/(health|system|metrics|history|disk|feeds|weather|forecast|settings|usb|auth)": "http://127.0.0.1:9000",
    },
  },
  test: {
    include: ["tests/**/*.test.js"],
  },
});
