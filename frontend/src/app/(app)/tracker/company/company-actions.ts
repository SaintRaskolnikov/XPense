"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { djangoJsonMutation, mutationError } from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";
import type { CompanyItem, CompanyProfileSummary } from "@/types/xpense";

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
  const result = await djangoJsonMutation<CompanyItem>(
    `/api/v1/company/resources/${resource}/`,
    "POST",
    companyBody(formData),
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
  const result = await djangoJsonMutation<CompanyItem>(
    `/api/v1/company/resources/${resource}/${itemId}/`,
    "PATCH",
    companyBody(formData),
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
