import type { NextConfig } from "next";

const rawDjangoBackendUrl = process.env.DJANGO_BACKEND_URL;
const djangoBackendUrl = (rawDjangoBackendUrl || "http://127.0.0.1:8000").replace(/\/$/, "");

function urlHost(value?: string) {
  if (!value) {
    return null;
  }

  try {
    const normalized = value.startsWith("http://") || value.startsWith("https://") ? value : `https://${value}`;
    return new URL(normalized).host.toLowerCase();
  } catch {
    return null;
  }
}

function assertValidBackendUrl() {
  if (process.env.VERCEL && !rawDjangoBackendUrl) {
    throw new Error(
      "DJANGO_BACKEND_URL must be set on the frontend Vercel project so legacy Django routes do not rewrite back to the frontend.",
    );
  }

  const backendHost = urlHost(djangoBackendUrl);
  const frontendHosts = [
    process.env.NEXT_PUBLIC_APP_URL,
    process.env.VERCEL_URL,
    process.env.VERCEL_BRANCH_URL,
    process.env.VERCEL_PROJECT_PRODUCTION_URL,
  ]
    .map(urlHost)
    .filter(Boolean);

  if (backendHost && frontendHosts.includes(backendHost)) {
    throw new Error(
      `DJANGO_BACKEND_URL points to the frontend host (${backendHost}). Set it to the separate Django backend deployment URL to avoid redirect loops.`,
    );
  }
}

assertValidBackendUrl();

const legacyDjangoSources = [
  "/logout/",
  "/edit-profile/",
  "/delete-profile/",
  "/change-password/",
  "/create/",
  "/join/",
  "/team/:path*",
  "/tracker/:path*",
];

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
        ...legacyDjangoSources.map((source) => ({
          source,
          destination: `${djangoBackendUrl}${source}`,
        })),
      ],
    };
  },
};

export default nextConfig;
