import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    // Vite's DNS-rebinding protection only allows localhost/127.0.0.1 by
    // default. This dev server is only ever reachable from inside the
    // Docker Compose network or via the host's own localhost:5173 mapping,
    // so disabling the host check entirely is safe here.
    allowedHosts: true,
  },
});
