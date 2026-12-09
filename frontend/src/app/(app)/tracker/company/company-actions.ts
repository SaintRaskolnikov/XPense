"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { djangoFormDataMutation, djangoJsonMutation, mutationError } from "@/lib/django/mutations";
import { getCompanyOverview } from "@/lib/django/bootstrap";
import type { MutationState } from "@/lib/django/mutation-state";
import type {
  CompanyBankReconciliationPayload,
  CompanyDashboardDetails,
  CompanyFiscalCalculationResponse,
  CompanyFiscalCalculationResult,
  CompanyFiscalSeedResponse,
  CompanyMileageGenerationPayload,
  CompanyItem,
  CompanyMileageMutationPayload,
  CompanyPayrollCalculation,
  CompanyPayrollMutationPayload,
  CompanyPayrollResult,
  CompanyRecord,
  CompanyProfileSummary,
  CompanyQrScanPayload,
  CompanySalaryPaymentMutationPayload,
  CompanyScheduledPayload,
} from "@/types/xpense";

export async function loadCompanyDashboardDetails(params: { year?: string; month?: string; recent_page?: string; page_size?: string }): Promise<CompanyDashboardDetails | null> {
  const payload = await getCompanyOverview(params);
  if (!payload) return null;
  return {
    stats: payload.stats,
    period: payload.period,
    annualStats: payload.annualStats,
    recentRecords: payload.recentRecords,
    recentRecordsPagination: payload.recentRecordsPagination,
    fiscalPeriodSummary: payload.fiscalPeriodSummary,
    bankAccounts: payload.bankAccounts,
  };
}

export type CompanyFiscalActionState = MutationState & {
  result?: CompanyFiscalCalculationResult;
  createdCount?: number;
};

export type CompanyPayrollActionState = MutationState & {
  result?: CompanyPayrollResult;
  calculation?: CompanyPayrollCalculation;
  nextUrl?: string;
};

export type CompanyPayrollPaymentActionState = MutationState & {
  paymentRecord?: CompanyRecord;
  nextUrl?: string;
};

export type CompanySalaryPaymentActionState = MutationState & {
  paymentRecord?: CompanyRecord;
  nextUrl?: string;
  employeeId?: number;
};

export type CompanyCounterpartyQuickActionState = MutationState & {
  createdCounterparty?: Pick<CompanyItem, "id" | "title">;
};

export async function dismissCompanyDeadlineAlertAction(id: number, dueDate: string): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/company/obligations/${id}/dismiss-alert/`, "POST", { due_date: dueDate });
  if (!result.ok) {
    return mutationError(result.payload, "Unable to dismiss this alert. Refresh the page and try again.");
  }
  revalidatePath("/tracker/company/");
  return { status: "success", message: "" };
}

function companyBody(formData: FormData) {
  const body: Record<string, string | boolean | string[]> = {};
  for (const [key, value] of formData.entries()) {
    if (typeof value !== "string") {
      continue;
    }
    if (key.endsWith("[]")) {
      const normalizedKey = key.slice(0, -2);
      const existing = body[normalizedKey];
      body[normalizedKey] = Array.isArray(existing) ? [...existing, value] : [value];
    } else if (key in body) {
      const existing = body[key];
      body[key] = Array.isArray(existing) ? [...existing, value] : [String(existing), value];
    } else {
      body[key] = value;
    }
  }
  for (const key of formData.getAll("__checkbox")) {
    if (typeof key === "string" && !(key in body)) {
      body[key] = false;
    }
  }
  return body;
}

function companyMultipartBody(formData: FormData) {
  const body = new FormData();
  for (const [key, value] of formData.entries()) {
    if (key === "__checkbox" || key === "next") {
      continue;
    }
    if (value instanceof File && value.size === 0) {
      continue;
    }
    if (key.endsWith("[]")) {
      body.append(key.slice(0, -2), value);
    } else {
      body.append(key, value);
    }
  }
  for (const key of formData.getAll("__checkbox")) {
    if (typeof key === "string" && !formData.has(key)) {
      body.append(key, "false");
    }
  }
  return body;
}

export async function selectCompanyAction(_state: MutationState, formData: FormData): Promise<MutationState> {
  const result = await djangoJsonMutation("/api/v1/company/select/", "POST", { profileId: formData.get("profileId") });
  if (!result.ok) {
    return mutationError(result.payload, "Unable to select company.");
  }
  revalidatePath("/", "layout");
  redirect("/tracker/company/");
}

export async function cancelCompanyInvitationAction(id: number, _state: MutationState): Promise<MutationState> {
  const result = await djangoJsonMutation(`/api/v1/company/invitations/${id}/`, "DELETE");
  if (!result.ok) {
    return mutationError(result.payload, "Unable to cancel invitation.");
  }
  revalidatePath("/tracker/company/members/");
  return { status: "success", message: "" };
}

export async function saveCompanySetupAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ profile: CompanyProfileSummary }>(
    "/api/v1/company/setup/",
    "POST",
    companyBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to save company profile.");
  }
  revalidatePath("/", "layout");
  redirect("/tracker/company/");
}

export async function createCompanyAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ profile: CompanyProfileSummary }>(
    "/api/v1/company/create/",
    "POST",
    companyBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to create company.");
  }
  revalidatePath("/", "layout");
  redirect("/tracker/company/");
}

export async function saveCompanyFiscalSettingsAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ detail?: string }>("/api/v1/company/settings/taxes/", "PATCH", companyBody(formData));
  if (!result.ok) {
    return mutationError(result.payload, "Unable to save fiscal settings.");
  }
  revalidatePath("/tracker/company/settings/taxes/");
  return { status: "success", message: result.payload.detail || "Settings saved." };
}

export async function createCompanyResourceAction(
  resource: string,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoFormDataMutation<CompanyItem>(
    `/api/v1/company/resources/${resource}/`,
    "POST",
    companyMultipartBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, `Unable to create ${resource}.`);
  }
  revalidatePath(`/tracker/company/${resource}/`);
  const next = String(formData.get("next") || "");
  if (resource === "records" && next.startsWith("/tracker/company/documents/add/")) {
    const separator = next.includes("?") ? "&" : "?";
    redirect(`${next}${separator}record=${result.payload.id}`);
  }
  redirect(next.startsWith("/tracker/company/") ? next : `/tracker/company/${resource}/`);
}

export async function createCompanyCounterpartyQuickAction(
  _previousState: CompanyCounterpartyQuickActionState,
  formData: FormData,
): Promise<CompanyCounterpartyQuickActionState> {
  const result = await djangoJsonMutation<CompanyItem>(
    "/api/v1/company/resources/counterparties/",
    "POST",
    companyBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to create this supplier or entity.");
  }
  revalidatePath("/tracker/company/counterparties/");
  revalidatePath("/tracker/company/records/");
  return {
    status: "success",
    message: "Supplier or entity created.",
    createdCounterparty: {
      id: result.payload.id,
      title: result.payload.title,
    },
  };
}

export async function updateCompanyResourceAction(
  resource: string,
  itemId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoFormDataMutation<CompanyItem>(
    `/api/v1/company/resources/${resource}/${itemId}/`,
    "PATCH",
    companyMultipartBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, `Unable to update ${resource}.`);
  }
  revalidatePath(`/tracker/company/${resource}/`);
  if (resource === "records") {
    revalidatePath("/tracker/company/");
    revalidatePath("/tracker/company/services/");
  }
  redirect(`/tracker/company/${resource}/${itemId}/`);
}

export async function deleteCompanyResourceAction(resource: string, itemId: number) {
  const result = await djangoJsonMutation<{ deactivated?: boolean }>(`/api/v1/company/resources/${resource}/${itemId}/`, "DELETE");
  if (!result.ok) {
    const reason = result.payload && typeof result.payload === "object" && "protected" in result.payload
      ? "blocked"
      : "failed";
    redirect(`/tracker/company/${resource}/${itemId}/delete/?deleteError=${reason}`);
  }
  revalidatePath(`/tracker/company/${resource}/`);
  if (result.payload?.deactivated) {
    redirect(`/tracker/company/${resource}/?deactivated=1`);
  }
  redirect(`/tracker/company/${resource}/`);
}

export async function bulkCompanyResourceAction(
  resource: string,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ detail?: string }>(
    `/api/v1/company/resources/${resource}/bulk/`,
    "POST",
    companyBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to update selected items.");
  }
  revalidatePath(`/tracker/company/${resource}/`);
  return { status: "success", message: result.payload.detail || "Selected items updated." };
}

export async function payCompanyObligationAction(
  obligationId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ detail?: string }>(
    `/api/v1/company/resources/obligations/${obligationId}/pay/`,
    "POST",
    {
      bank_account: String(formData.get("bank_account") || ""),
    },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to pay this fiscal obligation.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/obligations/");
  revalidatePath("/tracker/company/records/");
  redirect(`/tracker/company/obligations/${obligationId}/`);
}

export async function updateCompanyActivityAction(formData: FormData) {
  const result = await djangoJsonMutation(
    "/api/v1/company/activities/",
    "POST",
    {
      activity_id: String(formData.get("activity_id") || ""),
      action: String(formData.get("action") || ""),
    },
  );
  if (!result.ok) {
    redirect("/tracker/company/activities/");
  }
  const next = String(formData.get("next") || "/tracker/company/activities/");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/activities/");
  redirect(next.startsWith("/tracker/company/activities/") ? next : "/tracker/company/activities/");
}

export async function linkCompanyDocumentAction(
  documentId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ detail?: string }>(
    `/api/v1/company/resources/documents/${documentId}/link/`,
    "POST",
    {
      record_id: String(formData.get("record_id") || ""),
      settlement_index: String(formData.get("settlement_index") || ""),
      obligation_id: String(formData.get("obligation_id") || ""),
    },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to link this document.");
  }
  revalidatePath(`/tracker/company/documents/${documentId}/`);
  revalidatePath("/tracker/company/documents/");
  revalidatePath("/tracker/company/records/");
  revalidatePath("/tracker/company/obligations/");
  return { status: "success", message: result.payload.detail || "Document linked." };
}

export async function associateCompanyDocumentAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const documentId = String(formData.get("document_id") || "");
  const result = await djangoJsonMutation<{ detail?: string }>(
    `/api/v1/company/resources/documents/${documentId}/link/`,
    "POST",
    {
      record_id: String(formData.get("record_id") || ""),
      document_amount_resolution: String(formData.get("document_amount_resolution") || ""),
      document_discrepancy_note: String(formData.get("document_discrepancy_note") || ""),
    },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to link this document.");
  }
  revalidatePath("/tracker/company/documents/");
  revalidatePath("/tracker/company/records/");
  return { status: "success", message: result.payload.detail || "Document linked." };
}

export async function saveCompanyExpenseAnalysisViewAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ detail?: string }>(
    "/api/v1/company/reports/expenses/",
    "POST",
    companyBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to save this report view.");
  }
  revalidatePath("/tracker/company/reports/expenses/");
  return { status: "success", message: result.payload.detail || "Report view saved." };
}

export async function deleteCompanyExpenseAnalysisViewAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const viewId = String(formData.get("view_id") || "");
  if (!viewId) {
    return { status: "error", message: "Choose a saved view to delete." };
  }
  const result = await djangoJsonMutation<{ detail?: string } | null>(
    `/api/v1/company/reports/expenses/views/${viewId}/`,
    "DELETE",
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to delete this report view.");
  }
  revalidatePath("/tracker/company/reports/expenses/");
  return { status: "success", message: result.payload?.detail || "Report view deleted." };
}

export async function scanCompanyReceiptAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoFormDataMutation<CompanyQrScanPayload>(
    "/api/v1/company/records/scan/",
    "POST",
    companyMultipartBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to create a record from this QR invoice.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  revalidatePath("/tracker/company/documents/");
  redirect(result.payload.nextUrl);
}

export type DuplicateRecordPreview = {
  id: number; description: string; counterparty: string; counterpartyTaxId: string; project: string; issueDate: string; dueDate: string | null; paymentDate: string | null;
  paymentStatus: string; account: string; base: string; vat: string; withholding: string;
  total: string; documentId: number | null; invoiceNumber: string; notes: string;
  serviceKind: string; previouslySettled: string | null; payments: Array<{ date: string; amount: string }>; serviceInvoiceCount: number; serviceReceiptCount: number;
};
export type DuplicateReconcileState = MutationState & {
  preview?: { primary: DuplicateRecordPreview; duplicate: DuplicateRecordPreview; duplicatePaid: boolean; balanceToReverse: string; previewToken: string };
};

export async function reconcileCompanyDuplicateAction(
  id: number, previous: DuplicateReconcileState, form: FormData,
): Promise<DuplicateReconcileState> {
  const confirmed = form.get("confirm") === "on";
  const result = await djangoJsonMutation<DuplicateReconcileState["preview"]>(
    `/api/v1/company/records/${id}/reconcile-duplicate/`, "POST", {
      duplicate_id: form.get("duplicate_id"), confirm: confirmed, same_payment: form.get("same_payment") === "on",
      preview_token: form.get("preview_token") || "",
    },
  );
  if (!result.ok) return { ...mutationError(result.payload, "Unable to reconcile these records."), preview: previous.preview };
  if (!confirmed) return { status: "success", preview: result.payload };
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  revalidatePath("/tracker/company/services/");
  revalidatePath("/tracker/company/documents/");
  redirect(`/tracker/company/records/${id}/`);
}

export async function reimburseCompanyExpenseAction(
  recordId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ detail?: string }>(
    `/api/v1/company/records/${recordId}/reimbursements/`, "POST", companyBody(formData),
  );
  if (!result.ok) return mutationError(result.payload, "Unable to record reimbursement.");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  revalidatePath(`/tracker/company/records/${recordId}/`);
  redirect(`/tracker/company/records/${recordId}/`);
}

export async function correctCompanyReimbursementAction(
  recordId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const paymentId = String(formData.get("payment_id") || "");
  const result = await djangoJsonMutation<{ detail?: string }>(
    `/api/v1/company/records/${recordId}/reimbursements/${paymentId}/correct/`, "POST", companyBody(formData),
  );
  if (!result.ok) return mutationError(result.payload, "Unable to correct reimbursement.");
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  revalidatePath(`/tracker/company/records/${recordId}/`);
  redirect(`/tracker/company/records/${recordId}/`);
}

export async function importCompanyBankStatementAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const body = companyMultipartBody(formData);
  body.set("action", "import");
  const result = await djangoFormDataMutation<CompanyBankReconciliationPayload>(
    "/api/v1/company/bank-reconciliation/",
    "POST",
    body,
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to import the bank statement.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/bank-reconciliation/");
  return { status: "success", message: result.payload.message || "Bank statement imported." };
}

export async function reconcileBankLineAction(formData: FormData) {
  const result = await djangoJsonMutation<CompanyBankReconciliationPayload>(
    "/api/v1/company/bank-reconciliation/",
    "POST",
    {
      action: String(formData.get("action") || ""),
      line_id: String(formData.get("line_id") || ""),
      record_id: String(formData.get("record_id") || ""),
      settlement_index: String(formData.get("settlement_index") || ""),
    },
  );
  if (result.ok) {
    revalidatePath("/tracker/company/");
    revalidatePath("/tracker/company/bank-reconciliation/");
    revalidatePath("/tracker/company/records/");
  }
  const params = new URLSearchParams();
  for (const key of ["start", "end"]) {
    const value = String(formData.get(key) || "");
    if (value) params.set(key, value);
  }
  if (!result.ok) params.set("error", mutationError(result.payload, "Unable to reconcile this movement.").message || "Unable to reconcile this movement.");
  redirect(`/tracker/company/bank-reconciliation/${params.size ? `?${params}` : ""}`);
}

export async function reconcileCompanyGroupAction(formData: FormData) {
  const result = await djangoJsonMutation<CompanyBankReconciliationPayload>(
    "/api/v1/company/bank-reconciliation/",
    "POST",
    {
      action: "match",
      line_ids: formData.getAll("line_ids").map(String),
      record_ids: formData.getAll("record_ids").map(String),
      allow_partial: formData.get("allow_partial") === "on",
    },
  );
  const params = new URLSearchParams();
  if (!result.ok) {
    params.set("error", mutationError(result.payload, "Unable to reconcile these movements.").message || "Unable to reconcile these movements.");
  } else {
    revalidatePath("/tracker/company/");
    revalidatePath("/tracker/company/bank-reconciliation/");
    revalidatePath("/tracker/company/records/");
  }
  redirect(`/tracker/company/bank-reconciliation/${params.size ? `?${params}` : ""}`);
}

export async function createCompanyRecordFromBankLineAction(formData: FormData) {
  const result = await djangoJsonMutation<CompanyBankReconciliationPayload>(
    "/api/v1/company/bank-reconciliation/",
    "POST",
    {
      action: "create",
      line_id: String(formData.get("line_id") || ""),
      description: String(formData.get("description") || ""),
      category: String(formData.get("category") || ""),
    },
  );
  const params = new URLSearchParams();
  if (!result.ok) {
    params.set("error", mutationError(result.payload, "Unable to create the movement.").message || "Unable to create the movement.");
  } else {
    revalidatePath("/tracker/company/");
    revalidatePath("/tracker/company/bank-reconciliation/");
    revalidatePath("/tracker/company/records/");
  }
  redirect(`/tracker/company/bank-reconciliation/${params.size ? `?${params}` : ""}`);
}

export async function executeScheduledCompanyRecordsAction(formData: FormData) {
  const result = await djangoJsonMutation<CompanyScheduledPayload>(
    "/api/v1/company/scheduled/",
    "POST",
    {
      record_ids: formData.getAll("record_ids").map(String),
      fallback_bank_account: String(formData.get("fallback_bank_account") || ""),
    },
  );
  if (result.ok) {
    revalidatePath("/tracker/company/");
    revalidatePath("/tracker/company/scheduled/");
    revalidatePath("/tracker/company/records/");
  }
}

export async function markCompanyIncomePaidAction(
  recordId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ detail?: string }>(
    `/api/v1/company/records/${recordId}/pay/`,
    "POST",
    {
      payment_date: String(formData.get("payment_date") || ""),
      bank_account: formData.get("bank_account") ? Number(formData.get("bank_account")) : null,
      partial_payment: formData.get("partial_payment") === "on",
      settlement_amount: formData.get("settlement_amount") || null,
      remaining_before_payment: formData.get("remaining_before_payment") || null,
    },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to record this payment.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath(`/tracker/company/records/${recordId}/`);
  revalidatePath("/tracker/company/records/");
  revalidatePath("/tracker/company/services/");
  revalidatePath("/tracker/company/scheduled/");
  return { status: "success", message: result.payload.detail || "Payment recorded." };
}

export async function createCompanyMileageAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<CompanyMileageMutationPayload>(
    "/api/v1/company/calculators/mileage/",
    "POST",
    companyBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to calculate this mileage expense.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/calculators/mileage/");
  revalidatePath("/tracker/company/records/");
  redirect(result.payload.nextUrl);
}

export async function updateCompanyMileageAction(
  mileageId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<CompanyMileageMutationPayload>(
    `/api/v1/company/calculators/mileage/${mileageId}/`,
    "PATCH",
    companyBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to update this mileage trip.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/calculators/mileage/");
  revalidatePath("/tracker/company/records/");
  redirect(result.payload.nextUrl);
}

export async function generateCompanyMileageReimbursementsAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<CompanyMileageGenerationPayload>(
    "/api/v1/company/calculators/mileage/generate/",
    "POST",
    {
      year: formData.get("year"),
      month: formData.get("month"),
    },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to generate mileage reimbursements.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/records/");
  revalidatePath("/tracker/company/calculators/mileage/");
  return { status: "success", message: result.payload.detail };
}

export async function createCompanyPayrollAction(
  _previousState: CompanyPayrollActionState,
  formData: FormData,
): Promise<CompanyPayrollActionState> {
  const result = await djangoJsonMutation<CompanyPayrollMutationPayload>(
    "/api/v1/company/calculators/payroll/",
    "POST",
    companyBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to calculate payroll.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/calculators/payroll/");
  revalidatePath("/tracker/company/scheduled/");
  revalidatePath("/tracker/company/records/");
  return {
    status: "success",
    message: result.payload.detail || (result.payload.nextUrl ? "Payroll calculation saved and scheduled records created." : "Payroll calculation saved."),
    result: result.payload.result,
    calculation: result.payload.calculation,
    nextUrl: result.payload.nextUrl,
  };
}

export async function payCompanyPayrollAction(
  calculationId: number,
  _previousState: CompanyPayrollPaymentActionState,
  formData: FormData,
): Promise<CompanyPayrollPaymentActionState> {
  const result = await djangoJsonMutation<{
    detail?: string;
    record?: CompanyRecord;
    nextUrl?: string;
  }>(
    `/api/v1/company/calculators/payroll/${calculationId}/pay/`,
    "POST",
    { bank_account: String(formData.get("bank_account") || "") },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to record the salary payment.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/calculators/payroll/");
  revalidatePath("/tracker/company/scheduled/");
  revalidatePath("/tracker/company/records/");
  return {
    status: "success",
    message: result.payload.detail || "Salary payment recorded.",
    paymentRecord: result.payload.record,
    nextUrl: result.payload.nextUrl,
  };
}

export async function payCompanySalaryAction(
  _previousState: CompanySalaryPaymentActionState,
  formData: FormData,
): Promise<CompanySalaryPaymentActionState> {
  const result = await djangoJsonMutation<CompanySalaryPaymentMutationPayload>(
    "/api/v1/company/payroll/",
    "POST",
    {
      employee: String(formData.get("employee") || ""),
      period_month: String(formData.get("period_month") || ""),
      worked_days: String(formData.get("worked_days") || ""),
      overtime_policy: String(formData.get("overtime_policy") || "base_only"),
      overtime_cap_minutes: String(Number(formData.get("overtime_cap_hours") || 0) * 60 || ""),
    },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to record the salary payment.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/payroll/");
  revalidatePath("/tracker/company/calculators/payroll/");
  revalidatePath("/tracker/company/scheduled/");
  revalidatePath("/tracker/company/records/");
  return {
    status: "success",
    message: result.payload.detail,
    paymentRecord: result.payload.record,
    nextUrl: result.payload.nextUrl,
    employeeId: result.payload.calculation.employeeId || undefined,
  };
}

export async function saveCompanyTimesheetAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const id = String(formData.get("id") || "").trim();
  const body = {
    ...(id ? { id } : {}),
    employee: String(formData.get("employee") || ""),
    started_at: String(formData.get("started_at") || ""),
    ended_at: String(formData.get("ended_at") || ""),
    work_entity: String(formData.get("work_entity") || ""),
    status: String(formData.get("status") || "approved"),
    notes: String(formData.get("notes") || ""),
  };
  const result = await djangoJsonMutation<{ detail?: string }>(
    "/api/v1/company/timesheets/",
    id ? "PATCH" : "POST",
    body,
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to save the time entry.");
  }
  revalidatePath("/tracker/company/timesheets/");
  revalidatePath("/tracker/company/payroll/");
  return { status: "success", message: result.payload.detail || "Time entry saved." };
}

export async function deleteCompanyTimesheetAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ detail?: string }>(
    "/api/v1/company/timesheets/",
    "DELETE",
    { id: String(formData.get("id") || "") },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to delete the time entry.");
  }
  revalidatePath("/tracker/company/timesheets/");
  return { status: "success", message: "Time entry deleted." };
}

export async function calculateCompanyFiscalAction(
  _previousState: CompanyFiscalActionState,
  formData: FormData,
): Promise<CompanyFiscalActionState> {
  const result = await djangoJsonMutation<CompanyFiscalCalculationResponse>(
    "/api/v1/company/calculators/fiscal/",
    "POST",
    companyBody(formData),
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to calculate taxes for this scenario.");
  }
  return {
    status: "success",
    message: "Calculation ready.",
    result: result.payload.result,
  };
}

export async function seedCompanyFiscalObligationsAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<CompanyFiscalSeedResponse>(
    "/api/v1/company/calculators/fiscal/",
    "POST",
    {
      action: "seed_period_obligations",
      year: String(formData.get("year") || ""),
      month: String(formData.get("month") || ""),
    },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Unable to create fiscal obligations.");
  }
  revalidatePath("/tracker/company/");
  revalidatePath("/tracker/company/calculators/fiscal/");
  revalidatePath("/tracker/company/obligations/");
  return {
    status: "success",
    message:
      result.payload.detail ||
      (result.payload.createdCount === 0
        ? "No new obligations were needed for this period."
        : `${result.payload.createdCount} fiscal obligation(s) created.`),
  };
}
