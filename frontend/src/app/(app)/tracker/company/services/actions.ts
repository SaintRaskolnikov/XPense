"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { djangoJsonMutation, mutationError } from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";

function failure(payload: unknown, fallback: string): MutationState {
  const result = mutationError(payload, fallback);
  if (result.message !== fallback || !payload || typeof payload !== "object") return result;
  const messages = (value: unknown): string[] => {
    if (typeof value === "string") return [value];
    if (Array.isArray(value)) return value.flatMap(messages);
    if (value && typeof value === "object") return Object.values(value).flatMap(messages);
    return [];
  };
  return { ...result, message: messages(payload).join(" ") || fallback };
}

export async function saveService(id: number | null, _state: MutationState, form: FormData): Promise<MutationState> {
  const ids = form.getAll("procedure_id");
  const descriptions = form.getAll("description");
  const expected = form.getAll("expected");
  const procedures = descriptions.map((description, index) => ({
    ...(ids[index] ? { id: ids[index] } : {}),
    description,
    expected_amount: expected[index] || null,
  }));
  const result = await djangoJsonMutation(
    `/api/v1/company/services/${id ? `${id}/` : ""}`,
    id ? "PATCH" : "POST",
    { counterparty: form.get("counterparty"), service_date: form.get("service_date"), procedures },
  );
  if (!result.ok) return failure(result.payload, "Unable to save the service. Check the fields.");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/");
}

export async function saveReceipt(id: number, _state: MutationState, form: FormData): Promise<MutationState> {
  const ids = form.getAll("procedure_id");
  const amounts = form.getAll("allocation");
  const allocations = ids.flatMap((procedure, index) =>
    amounts[index] ? [{ procedure, amount: amounts[index] }] : [],
  );
  const result = await djangoJsonMutation(`/api/v1/company/services/${id}/receipts/`, "POST", {
    request_key: form.get("request_key"),
    amount: form.get("amount") || null,
    record_id: form.get("record_id") || null,
    payment_date: form.get("payment_date") || null,
    bank_account: form.get("bank_account") || null,
    close: form.get("close") === "on",
    allocations,
  });
  if (!result.ok) return failure(result.payload, "Unable to record the receipt. Check the fields.");
  revalidatePath("/tracker/company/services/");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  redirect("/tracker/company/services/");
}

export async function saveAllocations(id: number, receiptId: number, _state: MutationState, form: FormData): Promise<MutationState> {
  const ids = form.getAll("procedure_id");
  const amounts = form.getAll("allocation");
  const allocations = ids.flatMap((procedure, index) =>
    amounts[index] ? [{ procedure, amount: amounts[index] }] : [],
  );
  const result = await djangoJsonMutation(`/api/v1/company/services/${id}/receipts/${receiptId}/allocations/`, "PATCH", { allocations, amount: form.get("amount") });
  if (!result.ok) return failure(result.payload, "Unable to update the allocations.");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/");
}

export async function removeReceipt(id: number, receiptId: number, _state: MutationState, form: FormData): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/company/services/${id}/receipts/${receiptId}/allocations/`, "DELETE", { confirm: form.get("confirm") === "on" });
  if (!result.ok) return failure(result.payload, "Unable to remove the receipt.");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/");
}

export async function deleteService(id: number, _state: MutationState, form: FormData): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/company/services/${id}/`, "DELETE", { confirm: form.get("confirm") === "on" });
  if (!result.ok) return failure(result.payload, "Unable to delete the service.");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/");
}

export async function reopenService(id: number, _state: MutationState): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/company/services/${id}/reopen/`, "POST", {});
  if (!result.ok) return mutationError(result.payload, "Unable to reopen the service.");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/");
}
