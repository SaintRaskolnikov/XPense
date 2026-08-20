"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { djangoJsonMutation, formValue, mutationError } from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";
import type { Project, ProjectInvitation, ProjectTax } from "@/types/xpense";

export type ProjectScope = "personal" | "company";

function basePath(scope: ProjectScope) {
  return scope === "company" ? "/tracker/company/projects/" : "/tracker/projects/";
}

function projectBody(formData: FormData) {
  const body: Record<string, string | boolean | string[]> = {
    name: formValue(formData, "name"),
    description: formValue(formData, "description"),
    budget: formValue(formData, "budget"),
    source_account: formValue(formData, "source_account"),
    company_bank_account: formValue(formData, "company_bank_account"),
    status: formValue(formData, "status") || "active",
    start_date: formValue(formData, "start_date"),
    end_date: formValue(formData, "end_date"),
    show_in_main_movements: formData.get("show_in_main_movements") === "on",
  };
  if (formData.get("members_manage") === "1") {
    body.members = formData.getAll("members").map(String);
    body.member_role = formValue(formData, "member_role") || "editor";
  }
  return body;
}

export async function createProjectAction(
  scope: ProjectScope,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const endpoint = scope === "company" ? "/api/v1/company/projects/" : "/api/v1/projects/";
  const result = await djangoJsonMutation<{ project: Project }>(endpoint, "POST", projectBody(formData));
  if (!result.ok) {
    return mutationError(result.payload, "Não foi possível criar o projeto.");
  }
  revalidatePath(basePath(scope));
  redirect(`${basePath(scope)}${result.payload.project.id}/`);
}

export async function updateProjectAction(
  scope: ProjectScope,
  projectId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const endpoint = scope === "company" ? `/api/v1/company/projects/${projectId}/` : `/api/v1/projects/${projectId}/`;
  const result = await djangoJsonMutation<{ project: Project }>(endpoint, "PATCH", projectBody(formData));
  if (!result.ok) {
    return mutationError(result.payload, "Não foi possível guardar o projeto.");
  }
  revalidatePath(basePath(scope));
  revalidatePath(`${basePath(scope)}${projectId}/`);
  return { status: "success", message: "Projeto guardado." };
}

export async function inviteProjectMemberAction(
  projectId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ invitation: ProjectInvitation }>(
    `/api/v1/projects/${projectId}/invitations/`,
    "POST",
    {
      user_identifier: formValue(formData, "user_identifier"),
      role: formValue(formData, "role") || "viewer",
    },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Não foi possível enviar o convite.");
  }
  revalidatePath(`/tracker/projects/${projectId}/`);
  revalidatePath("/tracker/notifications/");
  return { status: "success", message: "Convite enviado." };
}

export async function respondProjectInvitationAction(
  invitationId: number,
  action: "accept" | "decline",
) {
  const result = await djangoJsonMutation(
    `/api/v1/projects/invitations/${invitationId}/respond/`,
    "POST",
    { action },
  );
  if (!result.ok) {
    return;
  }
  revalidatePath("/tracker/projects/");
  revalidatePath("/tracker/notifications/");
  revalidatePath("/tracker/dashboard/");
}

export async function createProjectTransactionAction(
  projectId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<{ project: Project }>(
    `/api/v1/projects/${projectId}/transactions/`,
    "POST",
    {
      description: formValue(formData, "description"),
      amount: formValue(formData, "amount"),
      category: formValue(formData, "category"),
      transaction_type: formValue(formData, "transaction_type") || "expense",
      tax_type: formValue(formData, "tax_type") || "none",
      tax_rate: formValue(formData, "tax_rate") || "0",
      tax_description: formValue(formData, "tax_description"),
      tax_entity: formValue(formData, "tax_entity"),
      tax_due_date: formValue(formData, "tax_due_date"),
    },
  );
  if (!result.ok) {
    return mutationError(result.payload, "Não foi possível criar o movimento do projeto.");
  }
  revalidatePath(`/tracker/projects/${projectId}/`);
  revalidatePath("/tracker/dashboard/");
  return { status: "success", message: "Movimento adicionado." };
}

export async function createProjectTaxAction(
  scope: ProjectScope,
  projectId: number,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const endpoint = scope === "company" ? `/api/v1/company/projects/${projectId}/taxes/` : `/api/v1/projects/${projectId}/taxes/`;
  const result = await djangoJsonMutation<{ tax: ProjectTax }>(endpoint, "POST", {
    tax_type: formValue(formData, "tax_type") || "other",
    description: formValue(formData, "description"),
    entity: formValue(formData, "entity"),
    base_amount: formValue(formData, "base_amount"),
    rate: formValue(formData, "rate"),
    amount: formValue(formData, "amount"),
    due_date: formValue(formData, "due_date"),
    status: formData.get("status") === "paid" ? "paid" : "charged",
  });
  if (!result.ok) {
    return mutationError(result.payload, "Não foi possível registar o imposto.");
  }
  revalidatePath(`${basePath(scope)}${projectId}/`);
  revalidatePath(scope === "company" ? "/tracker/company/" : "/tracker/dashboard/");
  return { status: "success", message: "Imposto registado." };
}

export async function payProjectTaxAction(scope: ProjectScope, projectId: number, taxId: number) {
  const endpoint = scope === "company"
    ? `/api/v1/company/projects/${projectId}/taxes/${taxId}/pay/`
    : `/api/v1/projects/${projectId}/taxes/${taxId}/pay/`;
  const result = await djangoJsonMutation(endpoint, "POST");
  if (!result.ok) {
    return;
  }
  revalidatePath(`${basePath(scope)}${projectId}/`);
  revalidatePath(scope === "company" ? "/tracker/company/" : "/tracker/dashboard/");
  redirect(`${basePath(scope)}${projectId}/`);
}
