"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { djangoJsonMutation, formValue, mutationError } from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";
import type { AppUser } from "@/types/xpense";

export async function updateProfileAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ user: AppUser }>("/api/v1/auth/profile/", "PATCH", {
    username: formValue(formData, "username"),
    email: formValue(formData, "email"),
    language: formValue(formData, "language"),
    selected_profile_picture: formValue(formData, "selected_profile_picture"),
  });
  if (!result.ok) {
    return mutationError(result.payload, "Unable to update profile.");
  }
  revalidatePath("/tracker/dashboard/");
  return { status: "success", message: "Profile updated." };
}

export async function changePasswordAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation("/api/v1/auth/change-password/", "POST", {
    old_password: formValue(formData, "old_password"),
    new_password: formValue(formData, "new_password"),
    new_password_confirm: formValue(formData, "new_password_confirm"),
  });
  if (!result.ok) {
    return mutationError(result.payload, "Unable to update password.");
  }
  return { status: "success", message: "Password updated." };
}

export async function deleteProfileAction() {
  const result = await djangoJsonMutation("/api/v1/auth/profile/delete/", "DELETE");
  if (!result.ok) {
    return;
  }
  redirect("/");
}

export async function logoutAction() {
  const result = await djangoJsonMutation("/api/v1/auth/logout/", "POST");
  if (!result.ok) {
    redirect("/");
  }
  redirect("/");
}
