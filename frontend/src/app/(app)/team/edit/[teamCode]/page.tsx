import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getTeam } from "@/lib/django/bootstrap";
import { updateTeamAction } from "@/app/(app)/team/team-actions";
import { TeamForm } from "@/app/(app)/team/team-form";

type EditTeamPageProps = {
  params: Promise<{ teamCode: string }>;
};

export default async function EditTeamPage({ params }: EditTeamPageProps) {
  const { teamCode } = await params;
  const payload = await getTeam(teamCode);
  if (!payload) {
    redirect("/");
  }
  const action = updateTeamAction.bind(null, teamCode);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Teams</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Edit team</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.team.name}</h2>
        </CardHeader>
        <CardContent>
          <TeamForm
            action={action}
            team={payload.team}
            pictureChoices={payload.teamPictureChoices}
            submitLabel="Save changes"
          />
        </CardContent>
      </Card>
    </div>
  );
}
