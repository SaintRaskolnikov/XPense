import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { CircleMinus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getContribution } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { excludeContributionAction } from "@/app/(app)/tracker/transaction-actions";
import { money } from "@/lib/xpense-format";

type ExcludeContributionPageProps = {
  params: Promise<{ contributionId: string }>;
};

export default async function ExcludeContributionPage({ params }: ExcludeContributionPageProps) {
  const { contributionId } = await params;
  const [payload, bootstrap] = await Promise.all([getContribution(contributionId), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  if (!payload.contribution) {
    notFound();
  }
  const action = excludeContributionAction.bind(null, Number(contributionId));
  const translations = bootstrap.translations;
  const language = bootstrap.user.language;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">{t("contribution", "Contribution")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("exclude_from_dashboard", "Exclude from dashboard")}</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.contribution.description}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-600">
            {formatTranslation(translations, "exclude_contribution_help", "This hides {amount} from your personal dashboard while keeping the team record intact.", {
              amount: money(payload.contribution.amount, language),
            })}
          </p>
          <form action={action} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <CircleMinus className="h-4 w-4" />
              {t("exclude", "Exclude")}
            </Button>
            <Button asChild variant="secondary">
              <Link href="/tracker/dashboard/">{t("cancel", "Cancel")}</Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
