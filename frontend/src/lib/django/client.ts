import { incomingCookieHeader } from "@/lib/django/cookies";
import { cache } from "react";
import { measureBody, measuredFetch } from "@/lib/django/performance";

export class DjangoApiError extends Error {
  status: number;
  payload: unknown;

  constructor(message: string, status: number, payload: unknown) {
    super(message);
    this.name = "DjangoApiError";
    this.status = status;
    this.payload = payload;
  }
}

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

export function getBackendUrl() {
  const rawBackendUrl = process.env.DJANGO_BACKEND_URL;
  if (process.env.VERCEL && !rawBackendUrl) {
    throw new Error("DJANGO_BACKEND_URL is required for the deployed Next.js frontend.");
  }

  const backendUrl = (rawBackendUrl || "http://127.0.0.1:8000").replace(/\/$/, "");
  const backendHost = urlHost(backendUrl);
  const frontendHosts = [
    process.env.NEXT_PUBLIC_APP_URL,
    process.env.VERCEL_URL,
    process.env.VERCEL_BRANCH_URL,
    process.env.VERCEL_PROJECT_PRODUCTION_URL,
  ]
    .map(urlHost)
    .filter(Boolean);

  if (backendHost && frontendHosts.includes(backendHost)) {
    throw new Error("DJANGO_BACKEND_URL must point to the Django backend, not the Next.js frontend.");
  }

  return backendUrl;
}

export async function responsePayload(response: Response) {
  const text = await measureBody(response, () => response.text());
  if (!text) {
    return null;
  }

  try {
    return JSON.parse(text);
  } catch {
    return {
      detail: text,
      nonJson: true,
    };
  }
}

async function readJsonResponse(response: Response, authenticated: boolean) {
  const payload = await responsePayload(response);

  if (!response.ok) {
    if (authenticated && (response.status === 401 || response.status === 403)) {
      return null;
    }
    throw new DjangoApiError("Django API request failed", response.status, payload);
  }

  return payload;
}

const cachedDjangoGet = cache(async function cachedDjangoGet(
  url: string,
  cookieHeader: string,
  authenticated: boolean,
) {
  const response = await measuredFetch(url, {
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
    },
  });

  return readJsonResponse(response, authenticated);
});

export async function djangoFetch<T>(
  path: string,
  init: RequestInit = {},
  options: { authenticated?: boolean } = {},
) {
  const cookieHeader = await incomingCookieHeader();
  const method = (init.method || "GET").toUpperCase();
  const authenticated = Boolean(options.authenticated);
  const isPlainGet = method === "GET" && !init.body && !init.headers;
  const url = `${getBackendUrl()}${path}`;

  if (isPlainGet) {
    return cachedDjangoGet(url, cookieHeader, authenticated) as Promise<T>;
  }

  const response = await measuredFetch(`${getBackendUrl()}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(init.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
      ...init.headers,
    },
  });

  return readJsonResponse(response, authenticated) as Promise<T>;
}
