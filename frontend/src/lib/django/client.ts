import { incomingCookieHeader } from "@/lib/django/cookies";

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

export function getBackendUrl() {
  return (process.env.DJANGO_BACKEND_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
}

export async function djangoFetch<T>(
  path: string,
  init: RequestInit = {},
  options: { authenticated?: boolean } = {},
) {
  const cookieHeader = await incomingCookieHeader();
  const response = await fetch(`${getBackendUrl()}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(init.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
      ...init.headers,
    },
  });

  const text = await response.text();
  const payload = text ? JSON.parse(text) : null;

  if (!response.ok) {
    if (options.authenticated && (response.status === 401 || response.status === 403)) {
      return null as T;
    }
    throw new DjangoApiError("Django API request failed", response.status, payload);
  }

  return payload as T;
}
