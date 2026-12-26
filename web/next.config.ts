import type { NextConfig } from "next";

// "npm run build" writes plain files to web/out, and the Python server sends them to the browser.
// So nothing but Python has to run in the end. "npm run dev" passes /api on to that server.
const dev = process.env.NODE_ENV === "development";

const config: NextConfig = dev
  ? { rewrites: async () => [{ source: "/api/:path*", destination: "http://127.0.0.1:8000/api/:path*" }] }
  : { output: "export", trailingSlash: true };

export default config;
