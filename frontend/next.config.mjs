// The UI talks to the Python API through a same-origin proxy (/api/* -> FORGE_API_URL).
const API = process.env.FORGE_API_URL || "http://127.0.0.1:8000";

/** @type {import('next').NextConfig} */
const nextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};

export default nextConfig;
