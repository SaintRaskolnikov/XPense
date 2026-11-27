import type { NextRequest } from "next/server";
import { getBackendUrl } from "@/lib/django/client";
import { measuredFetch } from "@/lib/django/performance";

const HOP_BY_HOP_HEADERS = new Set([
  "connection",
  "content-length",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
]);

function forwardedHeaders(request: NextRequest) {
  const headers = new Headers(request.headers);

  for (const header of HOP_BY_HOP_HEADERS) {
    headers.delete(header);
  }

  const host = request.headers.get("host");
  if (host) {
    headers.set("x-forwarded-host", host);
  }
  headers.set("x-forwarded-proto", request.nextUrl.protocol.replace(":", ""));

  return headers;
}

function backendRequestUrl(request: NextRequest) {
  const backendUrl = getBackendUrl();
  return new URL(`${request.nextUrl.pathname}${request.nextUrl.search}`, backendUrl).toString();
}

function responseHeaders(response: Response, request: NextRequest) {
  const headers = new Headers();
  const sourceHeaders = response.headers as Headers & { getSetCookie?: () => string[] };

  response.headers.forEach((value, key) => {
    const normalizedKey = key.toLowerCase();
    if (
      normalizedKey === "set-cookie" ||
      normalizedKey === "content-length" ||
      normalizedKey === "content-encoding" ||
      HOP_BY_HOP_HEADERS.has(normalizedKey)
    ) {
      return;
    }
    headers.set(key, value);
  });

  const backendOrigin = new URL(getBackendUrl()).origin;
  const location = headers.get("location");
  if (location) {
    const resolvedLocation = new URL(location, backendOrigin);
    if (resolvedLocation.origin === backendOrigin) {
      headers.set(
        "location",
        `${request.nextUrl.origin}${resolvedLocation.pathname}${resolvedLocation.search}${resolvedLocation.hash}`,
      );
    }
  }

  const setCookies = sourceHeaders.getSetCookie?.() || [];
  if (setCookies.length) {
    for (const setCookie of setCookies) {
      headers.append("set-cookie", setCookie);
    }
  } else {
    const combinedSetCookie = response.headers.get("set-cookie");
    if (combinedSetCookie) {
      headers.append("set-cookie", combinedSetCookie);
    }
  }

  return headers;
}

export async function proxyDjangoRequest(request: NextRequest) {
  const method = request.method.toUpperCase();
  const init: RequestInit & { duplex?: "half" } = {
    method,
    headers: forwardedHeaders(request),
    redirect: "manual",
    cache: "no-store",
  };

  if (method !== "GET" && method !== "HEAD") {
    init.body = request.body;
    init.duplex = "half";
  }

  const response = await measuredFetch(backendRequestUrl(request), init);

  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: responseHeaders(response, request),
  });
}

export const GET = proxyDjangoRequest;
export const POST = proxyDjangoRequest;
export const PUT = proxyDjangoRequest;
export const PATCH = proxyDjangoRequest;
export const DELETE = proxyDjangoRequest;
export const HEAD = proxyDjangoRequest;
export const OPTIONS = proxyDjangoRequest;
