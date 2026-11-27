import "server-only";

import { headers } from "next/headers";
import { getBackendUrl, responsePayload } from "@/lib/django/client";
import { freshIncomingCookieHeader, storeBackendCookies } from "@/lib/django/cookies";
import type { MutationState } from "@/lib/django/mutation-state";
import { measureBody, measuredFetch } from "@/lib/django/performance";

async function fetchCsrf() {
  const cookieHeader = await freshIncomingCookieHeader();
  const response = await measuredFetch(`${getBackendUrl()}/api/v1/csrf/`, {
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
    },
  });

  if (!response.ok) {
    throw new Error("Unable to initialize secure session.");
  }

  await storeBackendCookies(response);
  const payload = (await measureBody(response, () => response.json())) as { csrfToken: string };
  return payload.csrfToken;
}

async function currentAppOrigin() {
  const requestHeaders = await headers();
  const origin = requestHeaders.get("origin");
  if (origin) {
    return origin.replace(/\/$/, "");
  }
  const host = requestHeaders.get("x-forwarded-host") || requestHeaders.get("host");
  const protocol = requestHeaders.get("x-forwarded-proto") || "https";
  if (host) {
    return `${protocol}://${host}`.replace(/\/$/, "");
  }
  return (process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000").replace(/\/$/, "");
}

export function formValue(formData: FormData, name: string) {
  const value = formData.get(name);
  return typeof value === "string" ? value : "";
}

export function checkboxValue(formData: FormData, name: string) {
  return formData.get(name) === "on";
}

export function mutationError(payload: unknown, fallback: string): MutationState {
  if (payload && typeof payload === "object") {
    const maybePayload = payload as { detail?: string; errors?: Record<string, string[]> };
    return {
      status: "error",
      message: maybePayload.detail || fallback,
      fieldErrors: maybePayload.errors,
    };
  }
  return { status: "error", message: fallback };
}

export async function djangoJsonMutation<T>(
  path: string,
  method: "POST" | "PATCH" | "DELETE",
  body?: Record<string, unknown>,
) {
  const csrfToken = await fetchCsrf();
  const cookieHeader = await freshIncomingCookieHeader();
  const appUrl = await currentAppOrigin();
  const response = await measuredFetch(`${getBackendUrl()}${path}`, {
    method,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Origin: appUrl,
      Referer: `${appUrl}/`,
      "X-CSRFToken": csrfToken,
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });

  await storeBackendCookies(response);
  const payload = await responsePayload(response);

  if (!response.ok) {
    return {
      ok: false as const,
      payload,
    };
  }

  return {
    ok: true as const,
    payload: payload as T,
  };
}

export async function djangoFormDataMutation<T>(
  path: string,
  method: "POST" | "PATCH" | "DELETE",
  body: FormData,
) {
  const csrfToken = await fetchCsrf();
  const cookieHeader = await freshIncomingCookieHeader();
  const appUrl = await currentAppOrigin();
  const response = await measuredFetch(`${getBackendUrl()}${path}`, {
    method,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      Origin: appUrl,
      Referer: `${appUrl}/`,
      "X-CSRFToken": csrfToken,
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
    },
    body,
  });

  await storeBackendCookies(response);
  const payload = await responsePayload(response);

  if (!response.ok) {
    return {
      ok: false as const,
      payload,
    };
  }

  return {
    ok: true as const,
    payload: payload as T,
  };
}
