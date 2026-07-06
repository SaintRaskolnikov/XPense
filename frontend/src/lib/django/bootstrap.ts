import "server-only";

import { djangoFetch } from "@/lib/django/client";
import type { BootstrapPayload, PersonalDashboardPayload } from "@/types/xpense";

export async function getBootstrap() {
  return djangoFetch<BootstrapPayload | null>("/api/v1/bootstrap/", {}, { authenticated: true });
}

export async function getPersonalDashboard(params: { start?: string; end?: string } = {}) {
  const query = new URLSearchParams();
  if (params.start) {
    query.set("start", params.start);
  }
  if (params.end) {
    query.set("end", params.end);
  }

  return djangoFetch<PersonalDashboardPayload | null>(
    `/api/v1/personal/dashboard/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}
