/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${process.env.API_UPSTREAM || "http://taskcenter:8000"}/api/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;
