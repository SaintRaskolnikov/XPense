"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { djangoJsonMutation, formValue, mutationError } from "@/lib/django/mutations";
import type { MutationState } from "@/lib/django/mutation-state";
import type { TeamDetailsPayload, TeamSummary } from "@/types/xpense";

function teamBody(formData: FormData) {
  return {
    name: formValue(formData, "name"),
    description: formValue(formData, "description"),
    selected_team_picture: formValue(formData, "selected_team_picture"),
  };
}

export async function createTeamAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<TeamSummary>("/api/v1/teams/", "POST", teamBody(formData));
  if (!result.ok) {
    return mutationError(result.payload, "Unable to create team.");
  }
  revalidatePath("/team/list/");
  redirect("/team/list/");
}

export async function joinTeamAction(
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<TeamSummary>("/api/v1/teams/join/", "POST", {
    team_code: formValue(formData, "team_code").toUpperCase(),
  });
  if (!result.ok) {
    return mutationError(result.payload, "Unable to join team.");
  }
  revalidatePath("/team/list/");
  redirect("/team/list/");
}

export async function updateTeamAction(
  teamCode: string,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<TeamSummary>(`/api/v1/teams/${teamCode}/`, "PATCH", teamBody(formData));
  if (!result.ok) {
    return mutationError(result.payload, "Unable to update team.");
  }
  revalidatePath("/team/list/");
  redirect("/team/list/");
}

export async function deleteTeamAction(teamCode: string) {
  const result = await djangoJsonMutation(`/api/v1/teams/${teamCode}/`, "DELETE");
  if (!result.ok) {
    return;
  }
  revalidatePath("/team/list/");
  redirect("/team/list/");
}

export async function removeTeamMemberAction(teamCode: string, memberId: number) {
  const result = await djangoJsonMutation(`/api/v1/teams/${teamCode}/members/${memberId}/remove/`, "POST");
  if (!result.ok) {
    return;
  }
  revalidatePath("/team/list/");
  revalidatePath(`/tracker/team-details/${teamCode}/`);
  redirect("/team/list/");
}

export async function settleTeamAction(
  teamCode: string,
  _previousState: MutationState,
  formData: FormData,
): Promise<MutationState> {
  const result = await djangoJsonMutation<TeamDetailsPayload>(`/api/v1/teams/${teamCode}/settlements/`, "POST", {
    to_user: formValue(formData, "to_user"),
    amount: formValue(formData, "amount"),
    note: formValue(formData, "note"),
  });
  if (!result.ok) {
    return mutationError(result.payload, "Unable to record settlement.");
  }
  revalidatePath(`/tracker/team-details/${teamCode}/`);
  return { status: "success", message: result.payload.detail || "Settlement recorded." };
}

export async function confirmSettlementAction(teamCode: string, settlementId: number) {
  const result = await djangoJsonMutation(
    `/api/v1/teams/${teamCode}/settlements/${settlementId}/confirm/`,
    "POST",
  );
  if (!result.ok) {
    return;
  }
  revalidatePath(`/tracker/team-details/${teamCode}/`);
}
