import Link from "next/link";
import { redirect } from "next/navigation";
import { UserMinus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getTeam } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { removeTeamMemberAction } from "@/app/(app)/team/team-actions";

type RemoveMemberPageProps = {
  params: Promise<{ teamCode: string; memberId: string }>;
};

export default async function RemoveMemberPage({ params }: RemoveMemberPageProps) {
  const { teamCode, memberId } = await params;
  const [payload, bootstrap] = await Promise.all([getTeam(teamCode), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const member = payload.team.members?.find((row) => row.id === Number(memberId));
  const action = removeTeamMemberAction.bind(null, teamCode, Number(memberId));
  const translations = bootstrap.translations;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">{t("teams", "Teams")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("remove_member", "Remove member")}</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.team.name}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-600">
            {member
              ? formatTranslation(translations, "remove_member_prompt", "Remove {user} from this team?", { user: member.username })
              : t("remove_member_fallback_prompt", "Remove this member from the team?")}
          </p>
          <form action={action} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <UserMinus className="h-4 w-4" />
              {t("remove", "Remove")}
            </Button>
            <Button asChild variant="secondary">
              <Link href={`/tracker/team-details/${teamCode}/`}>{t("cancel", "Cancel")}</Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
