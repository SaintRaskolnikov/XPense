"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { checkboxValue, djangoJsonMutation, formValue, mutationError } from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";
import type { Investment } from "@/types/xpense";

function investmentBody(formData: FormData) {
  return {
    name: formValue(formData, "name"),
    investment_type: formValue(formData, "investment_type"),
    entity: formValue(formData, "entity"),
    account_reference: formValue(formData, "account_reference"),
    initial_amount: formValue(formData, "initial_amount"),
    current_value: formValue(formData, "current_value"),
    start_date: formValue(formData, "start_date"),
    end_date: formValue(formData, "end_date"),
    annual_interest_rate: formValue(formData, "annual_interest_rate"),
    rate_mode: formValue(formData, "rate_mode") || "fixed",
    rate_schedule: formValue(formData, "rate_schedule") || "[]",
    rate_variation_note: formValue(formData, "rate_variation_note"),
    interest_compounds: checkboxValue(formData, "interest_compounds"),
    compounding_frequency: formValue(formData, "compounding_frequency") || "none",
    annual_fee_rate: formValue(formData, "annual_fee_rate") || "0",
    estimated_tax_rate: formValue(formData, "estimated_tax_rate") || "0",
    status: formValue(formData, "status") || "active",
    notes: formValue(formData, "notes"),
  };
}

export async function createInvestmentAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<Investment>("/api/v1/investments/", "POST", investmentBody(formData));
  if (!result.ok) {
    return mutationError(result.payload, "Não foi possível criar o investimento.");
  }

  revalidatePath("/tracker/investments/");
  redirect("/tracker/investments/");
}

export async function updateInvestmentAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const investmentId = formValue(formData, "investment_id");
  const result = await djangoJsonMutation<Investment>(
    `/api/v1/investments/${investmentId}/`,
    "PATCH",
    investmentBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Não foi possível guardar o investimento.");
  }

  revalidatePath("/tracker/investments/");
  redirect("/tracker/investments/");
}

export async function addInvestmentContributionAction(
  investmentId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/investments/${investmentId}/contributions/`, "POST", {
    amount: formValue(formData, "amount"),
    contribution_date: formValue(formData, "contribution_date"),
  });
  if (!result.ok) return mutationError(result.payload, "Não foi possível registar o reforço.");
  revalidatePath("/tracker/investments/");
  redirect("/tracker/investments/");
}

export async function deleteInvestmentAction(formData: FormData) {
  const investmentId = formValue(formData, "investment_id");
  const result = await djangoJsonMutation<null>(`/api/v1/investments/${investmentId}/`, "DELETE");
  if (!result.ok) {
    redirect(`/tracker/investments/${investmentId}/delete/`);
  }
  revalidatePath("/tracker/investments/");
  redirect("/tracker/investments/");
}
