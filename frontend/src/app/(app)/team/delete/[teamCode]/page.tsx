import Link from "next/link";
import { redirect } from "next/navigation";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getTeam } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { deleteTeamAction } from "@/app/(app)/team/team-actions";

type DeleteTeamPageProps = {
  params: Promise<{ teamCode: string }>;
};

export default async function DeleteTeamPage({ params }: DeleteTeamPageProps) {
  const { teamCode } = await params;
  const [payload, bootstrap] = await Promise.all([getTeam(teamCode), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const action = deleteTeamAction.bind(null, teamCode);
  const translations = bootstrap.translations;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">{t("teams", "Teams")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("delete_team", "Delete team")}</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.team.name}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-600">
            {t("delete_team_help", "Deleting a team removes its shared workspace and related links.")}
          </p>
          <form action={action} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <Trash2 className="h-4 w-4" />
              {t("delete_team", "Delete team")}
            </Button>
            <Button asChild variant="secondary">
              <Link href="/team/list/">{t("cancel", "Cancel")}</Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
