"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { djangoFormDataMutation, djangoJsonMutation, mutationError } from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";
import type { PersonalBankStatementPayload } from "@/types/xpense";

export async function importPersonalBankStatementAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  formData.set("action", "import");
  const result = await djangoFormDataMutation<PersonalBankStatementPayload>(
    "/api/v1/personal/bank-statement/",
    "POST",
    formData,
  );
  if (!result.ok) return mutationError(result.payload, "Unable to import bank statement.");
  revalidatePath("/tracker/bank-statement/");
  revalidatePath("/tracker/dashboard/");
  return { status: "success", message: result.payload.message || "Bank statement imported." };
}

export async function createPersonalMovementAction(formData: FormData) {
  const result = await djangoJsonMutation<PersonalBankStatementPayload>(
    "/api/v1/personal/bank-statement/",
    "POST",
    {
      action: String(formData.get("action") || "create"),
      line_id: String(formData.get("line_id") || ""),
      description: String(formData.get("description") || ""),
      category: String(formData.get("category") || ""),
      amount: String(formData.get("amount") || ""),
    },
  );
  const params = new URLSearchParams();
  if (!result.ok) {
    params.set("error", mutationError(result.payload, "Unable to create movement.").message || "Unable to create movement.");
  } else {
    revalidatePath("/tracker/bank-statement/");
    revalidatePath("/tracker/dashboard/");
  }
  redirect(`/tracker/bank-statement/${params.size ? `?${params}` : ""}`);
}
