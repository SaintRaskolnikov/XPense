import "server-only";

import { headers } from "next/headers";

type Timing = {
  navigationId: string | null;
  fetchId: string;
  route: string;
  method: string;
  started: number;
  headersMs: number;
};

const timings = new WeakMap<Response, Timing>();

function routeLabel(url: string) {
  const path = new URL(url).pathname;
  const known = new Set([
    "/api/v1/bootstrap/",
    "/api/v1/csrf/",
    "/api/v1/company/select/",
    "/api/v1/company/",
    "/api/v1/personal/dashboard/",
    "/api/v1/reports/balance-data/",
  ]);
  if (known.has(path)) return path;
  if (/^\/tracker\/company\/export\/\d+\/\d+\/?$/.test(path)) return "/tracker/company/export/:year/:month/";
  return "other";
}

function emit(timing: Timing, status: number | null, phase: string) {
  console.info(JSON.stringify({
    event: "next_django_fetch",
    navigation_id: timing.navigationId,
    fetch_id: timing.fetchId,
    route: timing.route,
    method: timing.method,
    status,
    phase,
    headers_ms: Math.round(timing.headersMs * 100) / 100,
    duration_ms: Math.round((performance.now() - timing.started) * 100) / 100,
  }));
}

export async function measuredFetch(url: string, init: RequestInit) {
  if (process.env.PERFORMANCE_LOGGING !== "true") return fetch(url, init);

  const navigationId = (await headers()).get("x-performance-id");
  const fetchId = crypto.randomUUID();
  const outgoingHeaders = new Headers(init.headers);
  if (navigationId) outgoingHeaders.set("x-performance-id", navigationId);
  outgoingHeaders.set("x-performance-fetch-id", fetchId);
  const started = performance.now();
  const timing: Timing = {
    navigationId, fetchId, route: routeLabel(url), method: (init.method || "GET").toUpperCase(),
    started, headersMs: 0,
  };
  try {
    const response = await fetch(url, { ...init, headers: outgoingHeaders });
    timing.headersMs = performance.now() - started;
    timings.set(response, timing);
    emit(timing, response.status, "headers");
    return response;
  } catch (error) {
    timing.headersMs = performance.now() - started;
    emit(timing, null, "error");
    throw error;
  }
}

export async function measureBody<T>(response: Response, read: () => Promise<T>) {
  let phase = "body";
  try {
    return await read();
  } catch (error) {
    phase = "body_error";
    throw error;
  } finally {
    const timing = timings.get(response);
    if (timing) {
      emit(timing, response.status, phase);
      timings.delete(response);
    }
  }
}
