import type { NextConfig } from "next";

const djangoBackendUrl = process.env.DJANGO_BACKEND_URL || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  trailingSlash: true,
  images: {
    remotePatterns: [
      {
        protocol: "https",
        hostname: "res.cloudinary.com",
      },
    ],
  },
  async rewrites() {
    return {
      beforeFiles: [
        {
          source: "/api/v1/:path*",
          destination: `${djangoBackendUrl}/api/v1/:path*`,
        },
        {
          source: "/admin/:path*",
          destination: `${djangoBackendUrl}/admin/:path*`,
        },
        {
          source: "/static/:path*",
          destination: `${djangoBackendUrl}/static/:path*`,
        },
        {
          source: "/media/:path*",
          destination: `${djangoBackendUrl}/media/:path*`,
        }
      ],
      fallback: [
        {
          source: "/:path*",
          destination: `${djangoBackendUrl}/:path*`,
        }
      ],
    };
  },
};

export default nextConfig;
