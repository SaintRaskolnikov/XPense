import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getTeams } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { createTeamAction } from "@/app/(app)/team/team-actions";
import { TeamForm } from "@/app/(app)/team/team-form";

export default async function CreateTeamPage() {
  const [payload, bootstrap] = await Promise.all([getTeams(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{t("teams", "Teams")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("create_team", "Create team")}</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{t("team_details", "Team details")}</h2>
        </CardHeader>
        <CardContent>
          <TeamForm
            action={createTeamAction}
            pictureChoices={payload.teamPictureChoices}
            submitLabel={t("create_team", "Create team")}
            translations={translations}
          />
        </CardContent>
      </Card>
    </div>
  );
}
