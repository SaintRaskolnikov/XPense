import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getTeams } from "@/lib/django/bootstrap";
import { createTeamAction } from "@/app/(app)/team/team-actions";
import { TeamForm } from "@/app/(app)/team/team-form";

export default async function CreateTeamPage() {
  const payload = await getTeams();
  if (!payload) {
    redirect("/");
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Teams</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Create team</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Team details</h2>
        </CardHeader>
        <CardContent>
          <TeamForm action={createTeamAction} pictureChoices={payload.teamPictureChoices} submitLabel="Create team" />
        </CardContent>
      </Card>
    </div>
  );
}
