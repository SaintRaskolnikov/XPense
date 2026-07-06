"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { djangoFormDataMutation, djangoJsonMutation, mutationError } from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";
import type {
  CompanyBankReconciliationPayload,
  CompanyItem,
  CompanyProfileSummary,
  CompanyQrScanPayload,
  CompanyScheduledPayload,
} from "@/types/xpense";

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
    if (key === "__checkbox") {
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
  revalidatePath("/tracker/company/");
  redirect("/tracker/company/");
}

export async function saveCompanyFiscalSettingsAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation("/api/v1/company/settings/taxes/", "PATCH", companyBody(formData));
  if (!result.ok) {
    return mutationError(result.payload, "Unable to save fiscal settings.");
  }
  revalidatePath("/tracker/company/settings/taxes/");
  return { status: "success", message: "Settings saved." };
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
  redirect(`/tracker/company/${resource}/`);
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
  redirect(`/tracker/company/${resource}/${itemId}/`);
}

export async function deleteCompanyResourceAction(resource: string, itemId: number) {
  const result = await djangoJsonMutation(`/api/v1/company/resources/${resource}/${itemId}/`, "DELETE");
  if (!result.ok) {
    return;
  }
  revalidatePath(`/tracker/company/${resource}/`);
  redirect(`/tracker/company/${resource}/`);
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
    },
  );
  if (result.ok) {
    revalidatePath("/tracker/company/");
    revalidatePath("/tracker/company/bank-reconciliation/");
    revalidatePath("/tracker/company/records/");
  }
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
