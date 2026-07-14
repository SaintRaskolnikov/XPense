import Link from "next/link";
import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { getBootstrap } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { joinTeamAction } from "@/app/(app)/team/team-actions";
import { JoinTeamForm } from "@/app/(app)/team/join-team-form";

export default async function JoinTeamPage() {
  const bootstrap = await getBootstrap();
  if (!bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{t("teams", "Teams")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("join_team", "Join team")}</h1>
        <p className="mt-2 text-sm text-slate-600">
          {t("team_join_help", "Enter the six-character team code shared by the creator.")}
        </p>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{t("team_code", "Team code")}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <JoinTeamForm action={joinTeamAction} translations={translations} />
          <Button asChild variant="secondary">
            <Link href="/team/list/">{t("back_to_teams", "Back to teams")}</Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
