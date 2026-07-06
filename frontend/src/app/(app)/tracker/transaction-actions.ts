"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { checkboxValue, djangoJsonMutation, formValue, mutationError } from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";
import type { SplitMutationPayload, TransactionMutationPayload } from "@/types/xpense";

function transactionBody(formData: FormData) {
  return {
    description: formValue(formData, "description"),
    amount: formValue(formData, "amount"),
    category: formValue(formData, "category"),
    team: formValue(formData, "team"),
    transaction_type: formValue(formData, "transaction_type") || "expense",
  };
}

export async function createTransactionAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<TransactionMutationPayload>(
    "/api/v1/transactions/",
    "POST",
    transactionBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to create transaction.");
  }
  revalidatePath("/tracker/dashboard/");
  redirect(result.payload.nextUrl);
}

export async function updateTransactionAction(
  transactionHash: string,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<TransactionMutationPayload>(
    `/api/v1/transactions/${transactionHash}/`,
    "PATCH",
    transactionBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to update transaction.");
  }
  revalidatePath("/tracker/dashboard/");
  redirect(result.payload.nextUrl);
}

export async function deleteTransactionAction(transactionHash: string) {
  const result = await djangoJsonMutation(`/api/v1/transactions/${transactionHash}/`, "DELETE");
  if (!result.ok) {
    return;
  }
  revalidatePath("/tracker/dashboard/");
  redirect("/tracker/dashboard/");
}

export async function submitSplitAction(
  transactionHash: string,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const body: Record<string, string | boolean> = {
    split_mode: formValue(formData, "split_mode") || "equal",
    payer_id: formValue(formData, "payer_id"),
    include_payer_in_split: checkboxValue(formData, "include_payer_in_split"),
  };
  for (const [key, value] of formData.entries()) {
    if (typeof value === "string" && /^(amount|percentage|share)_/.test(key)) {
      body[key] = value;
    }
  }

  const result = await djangoJsonMutation<SplitMutationPayload>(
    `/api/v1/transactions/${transactionHash}/contributions/`,
    "POST",
    body,
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to save the split.");
  }
  revalidatePath("/team/list/");
  revalidatePath(`/tracker/team-details/${result.payload.teamCode}/`);
  redirect(`/tracker/team-details/${result.payload.teamCode}/`);
}

export async function excludeContributionAction(contributionId: number) {
  const result = await djangoJsonMutation(`/api/v1/contributions/${contributionId}/exclude/`, "POST");
  if (!result.ok) {
    return;
  }
  revalidatePath("/tracker/dashboard/");
  redirect("/tracker/dashboard/");
}
