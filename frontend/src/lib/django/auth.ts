"use server";

import { redirect } from "next/navigation";
import { headers } from "next/headers";
import { getBackendUrl, responsePayload } from "@/lib/django/client";
import { freshIncomingCookieHeader, storeBackendCookies } from "@/lib/django/cookies";
import { measureBody, measuredFetch } from "@/lib/django/performance";

export type AuthActionState = {
  status: "idle" | "error";
  message?: string;
  fieldErrors?: Record<string, string[]>;
};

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

async function postAuth(path: string, body: Record<string, FormDataEntryValue | null>) {
  const csrfToken = await fetchCsrf();
  const cookieHeader = await freshIncomingCookieHeader();
  const appUrl = await currentAppOrigin();
  const response = await measuredFetch(`${getBackendUrl()}${path}`, {
    method: "POST",
    cache: "no-store",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Origin: appUrl,
      Referer: `${appUrl}/`,
      "X-CSRFToken": csrfToken,
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
    },
    body: JSON.stringify(body),
  });

  await storeBackendCookies(response);
  const payload = await responsePayload(response);

  if (!response.ok) {
    return {
      ok: false,
      payload,
    };
  }

  return {
    ok: true,
    payload,
  };
}

function authError(payload: unknown, fallback: string): AuthActionState {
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

export async function loginAction(
  _previousState: AuthActionState,
  formData: FormData,
): Promise<AuthActionState> {
  const result = await postAuth("/api/v1/auth/login/", {
    username: formData.get("username"),
    password: formData.get("password"),
  });

  if (!result.ok) {
    return authError(result.payload, "Could not sign in with those credentials.");
  }

  redirect("/tracker/dashboard/");
}

export async function registerAction(
  _previousState: AuthActionState,
  formData: FormData,
): Promise<AuthActionState> {
  const result = await postAuth("/api/v1/auth/register/", {
    username: formData.get("username"),
    email: formData.get("email"),
    password: formData.get("password"),
    password_confirm: formData.get("password_confirm"),
    language: formData.get("language") || "en",
  });

  if (!result.ok) {
    return authError(result.payload, "Could not create the account.");
  }

  redirect("/tracker/dashboard/");
}
