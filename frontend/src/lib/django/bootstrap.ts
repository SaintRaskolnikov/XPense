import "server-only";

import { djangoFetch } from "@/lib/django/client";
import type { BootstrapPayload, PersonalDashboardPayload } from "@/types/xpense";

export async function getBootstrap() {
  return djangoFetch<BootstrapPayload | null>("/api/v1/bootstrap/", {}, { authenticated: true });
}

export async function getPersonalDashboard() {
  return djangoFetch<PersonalDashboardPayload | null>(
    "/api/v1/personal/dashboard/",
    {},
    { authenticated: true },
  );
}
