"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import {
  checkboxValue,
  djangoJsonMutation,
  formValue,
  mutationError,
} from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";
import type { Subscription } from "@/types/xpense";

function subscriptionBody(formData: FormData) {
  return {
    name: formValue(formData, "name"),
    description: formValue(formData, "description"),
    category: formValue(formData, "category"),
    amount: formValue(formData, "amount"),
    periodicity: formValue(formData, "periodicity"),
    start_date: formValue(formData, "start_date"),
    is_active: checkboxValue(formData, "is_active"),
  };
}

export async function createSubscriptionAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<Subscription>(
    "/api/v1/subscriptions/",
    "POST",
    subscriptionBody(formData),
  );

  if (!result.ok) {
    return mutationError(result.payload, "Could not create the subscription.");
  }

  revalidatePath("/tracker/subscriptions/");
  redirect("/tracker/subscriptions/");
}

export async function updateSubscriptionAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const subscriptionId = formValue(formData, "subscription_id");
  const result = await djangoJsonMutation<Subscription>(
    `/api/v1/subscriptions/${subscriptionId}/`,
    "PATCH",
    subscriptionBody(formData),
  );

  if (!result.ok) {
    return mutationError(result.payload, "Could not update the subscription.");
  }

  revalidatePath("/tracker/subscriptions/");
  redirect("/tracker/subscriptions/");
}

export async function renewSubscriptionAction(formData: FormData) {
  const subscriptionId = formValue(formData, "subscription_id");
  await djangoJsonMutation<Subscription>(`/api/v1/subscriptions/${subscriptionId}/renew/`, "POST");
  revalidatePath("/tracker/subscriptions/");
  revalidatePath("/tracker/dashboard/");
}

export async function cancelSubscriptionAction(formData: FormData) {
  const subscriptionId = formValue(formData, "subscription_id");
  await djangoJsonMutation<Subscription>(`/api/v1/subscriptions/${subscriptionId}/cancel/`, "POST");
  revalidatePath("/tracker/subscriptions/");
  revalidatePath("/tracker/dashboard/");
}

export async function deleteSubscriptionAction(formData: FormData) {
  const subscriptionId = formValue(formData, "subscription_id");
  await djangoJsonMutation<null>(`/api/v1/subscriptions/${subscriptionId}/`, "DELETE");
  revalidatePath("/tracker/subscriptions/");
  redirect("/tracker/subscriptions/");
}
