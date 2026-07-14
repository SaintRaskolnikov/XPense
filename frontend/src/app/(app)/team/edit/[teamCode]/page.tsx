import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getTeam } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { updateTeamAction } from "@/app/(app)/team/team-actions";
import { TeamForm } from "@/app/(app)/team/team-form";

type EditTeamPageProps = {
  params: Promise<{ teamCode: string }>;
};

export default async function EditTeamPage({ params }: EditTeamPageProps) {
  const { teamCode } = await params;
  const [payload, bootstrap] = await Promise.all([getTeam(teamCode), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const action = updateTeamAction.bind(null, teamCode);
  const translations = bootstrap.translations;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{t("teams", "Teams")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("edit_team", "Edit team")}</h1>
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
            submitLabel={t("save_changes", "Save changes")}
            translations={translations}
          />
        </CardContent>
      </Card>
    </div>
  );
}
