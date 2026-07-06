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
import type { Goal } from "@/types/xpense";

function goalBody(formData: FormData) {
  return {
    name: formValue(formData, "name"),
    category: formValue(formData, "category"),
    description: formValue(formData, "description"),
    target_amount: formValue(formData, "target_amount"),
    current_amount: formValue(formData, "current_amount"),
    target_date: formValue(formData, "target_date"),
    is_completed: checkboxValue(formData, "is_completed"),
  };
}

export async function createGoalAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<Goal>("/api/v1/goals/", "POST", goalBody(formData));

  if (!result.ok) {
    return mutationError(result.payload, "Could not create the goal.");
  }

  revalidatePath("/tracker/goals-progress/");
  redirect("/tracker/goals-progress/");
}

export async function updateGoalAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const goalId = formValue(formData, "goal_id");
  const result = await djangoJsonMutation<Goal>(`/api/v1/goals/${goalId}/`, "PATCH", goalBody(formData));

  if (!result.ok) {
    return mutationError(result.payload, "Could not update the goal.");
  }

  revalidatePath("/tracker/goals-progress/");
  redirect("/tracker/goals-progress/");
}

export async function deleteGoalAction(formData: FormData) {
  const goalId = formValue(formData, "goal_id");
  await djangoJsonMutation<null>(`/api/v1/goals/${goalId}/`, "DELETE");
  revalidatePath("/tracker/goals-progress/");
  redirect("/tracker/goals-progress/");
}
