"use server";

import { revalidatePath } from "next/cache";
import { djangoJsonMutation } from "@/lib/django/mutations";

export async function markNotificationReadAction(alertId: number, filter: string) {
  await djangoJsonMutation("/api/v1/notifications/", "POST", {
    action: "mark_read",
    alert_id: String(alertId),
    filter,
  });
  revalidatePath("/tracker/notifications/");
}

export async function markAllNotificationsReadAction(filter: string) {
  await djangoJsonMutation("/api/v1/notifications/", "POST", {
    action: "mark_all_read",
    filter,
  });
  revalidatePath("/tracker/notifications/");
}
