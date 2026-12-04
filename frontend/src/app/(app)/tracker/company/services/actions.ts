"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { djangoFormDataMutation, djangoJsonMutation, mutationError } from "@/lib/django/mutations";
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

function nextCompanyHref(form: FormData, fallback: string) {
  const next = String(form.get("next") || "");
  return next.startsWith("/tracker/company/") ? next : fallback;
}

export async function saveService(id: number | null, _state: MutationState, form: FormData): Promise<MutationState> {
  const ids = form.getAll("procedure_id");
  const descriptions = form.getAll("description");
  const expected = form.getAll("expected");
  const patientReferences = form.getAll("patient_reference");
  const procedures = descriptions.map((description, index) => ({
    ...(ids[index] ? { id: ids[index] } : {}),
    description,
    patient_reference: patientReferences[index] || "",
    expected_amount: expected[index] || null,
  }));
  const result = await djangoJsonMutation(
    `/api/v1/company/services/${id ? `${id}/` : ""}`,
    id ? "PATCH" : "POST",
    { counterparty: form.get("counterparty"), service_date: form.get("service_date"), employee: form.get("employee") || null, procedures },
  );
  if (!result.ok) return failure(result.payload, "Unable to save the service. Check the fields.");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/services/");
  redirect(nextCompanyHref(form, "/tracker/company/services/"));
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
  revalidatePath("/tracker/company/");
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
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/");
}

export async function createServiceInvoice(_state: MutationState, form: FormData): Promise<MutationState> {
  const ids = form.getAll("procedure_id");
  const amounts = form.getAll("item_amount");
  const billingMode = String(form.get("billing_mode") || "itemized");
  const result = await djangoJsonMutation("/api/v1/company/service-invoices/", "POST", {
    request_key: form.get("request_key"),
    counterparty: form.get("counterparty"),
    issue_date: form.get("issue_date"),
    due_date: form.get("due_date") || null,
    reference: form.get("reference"),
    vat_amount: form.get("vat_amount") || "0",
    withholding_amount: form.get("withholding_amount") || "0",
    billing_mode: billingMode,
    base_amount: billingMode === "total" ? form.get("base_amount") : null,
    document_id: form.get("document_id") || null,
    items: ids.map((procedure, index) => ({ procedure, amount: billingMode === "total" ? null : amounts[index] })),
  });
  if (!result.ok) return failure(result.payload, "Unable to register the invoice.");
  if (form.get("initial_status") === "paid") {
    const invoice = result.payload as { id: number };
    const payment = await djangoJsonMutation(`/api/v1/company/service-invoices/${invoice.id}/payment/`, "POST", {
      payment_date: form.get("payment_date"),
      bank_account: form.get("payment_bank_account"),
      service_kind: form.get("payment_service_kind"),
    });
    if (!payment.ok) {
      revalidatePath("/tracker/company/");
      revalidatePath("/tracker/company/services/");
      return failure(payment.payload, "A fatura foi registada, mas o recebimento não foi criado. A fatura continua por pagar.");
    }
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  revalidatePath("/tracker/company/services/");
  redirect(nextCompanyHref(form, "/tracker/company/services/invoices/"));
}

export async function reconcileServiceInvoice(id: number, _state: MutationState, form: FormData): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/company/service-invoices/${id}/payment/`, "POST", { record_id: form.get("record_id") });
  if (!result.ok) return failure(result.payload, "Unable to associate the receipt.");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/services/");
  redirect(nextCompanyHref(form, "/tracker/company/services/receipts/"));
}

export async function receiveServiceInvoice(id: number, _state: MutationState, form: FormData): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/company/service-invoices/${id}/payment/`, "POST", {
    bank_account: form.get("bank_account"), payment_date: form.get("payment_date"),
    partial_payment: form.get("partial_payment") === "on",
    settlement_amount: form.get("settlement_amount") || null,
    remaining_before_payment: form.get("remaining_before_payment") || null,
  });
  if (!result.ok) return failure(result.payload, "Unable to register the receipt.");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/receipts/");
}

export async function unlinkServiceInvoicePayment(id: number, _state: MutationState, form: FormData): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/company/service-invoices/${id}/payment/`, "DELETE", { confirm: form.get("confirm") === "on" });
  if (!result.ok) return failure(result.payload, "Unable to remove the receipt association.");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/#service-invoices");
}

export async function deleteServiceInvoice(id: number, _state: MutationState, form: FormData): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/company/service-invoices/${id}/`, "DELETE", { confirm: form.get("confirm") === "on" });
  if (!result.ok) return failure(result.payload, "Unable to remove the invoice.");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/#service-invoices");
}

export async function attachServiceInvoiceDocument(id: number, _state: MutationState, form: FormData): Promise<MutationState> {
  const result = await djangoFormDataMutation(`/api/v1/company/service-invoices/${id}/`, "PATCH", form);
  if (!result.ok) return failure(result.payload, "Unable to update the document.");
  revalidatePath("/tracker/company/services/");
  redirect("/tracker/company/services/#service-invoices");
}
