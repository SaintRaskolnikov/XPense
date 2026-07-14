import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getSplitContext } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { submitSplitAction } from "@/app/(app)/tracker/transaction-actions";
import { SplitContributionForm } from "@/app/(app)/tracker/split-contribution-form";
import { money } from "@/lib/xpense-format";

type AddContributionPageProps = {
  params: Promise<{ transactionHash: string }>;
};

export default async function AddContributionPage({ params }: AddContributionPageProps) {
  const { transactionHash } = await params;
  const [context, bootstrap] = await Promise.all([getSplitContext(transactionHash), getBootstrap()]);
  if (!context || !bootstrap) {
    redirect("/");
  }
  const action = submitSplitAction.bind(null, transactionHash);
  const translations = bootstrap.translations;
  const language = bootstrap.user.language;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{t("team_split", "Team split")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
          {formatTranslation(translations, "split_transaction_title", "Split {description}", {
            description: context.transaction.description,
          })}
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          {formatTranslation(translations, "split_transaction_help", "{amount} across {count} members.", {
            amount: money(context.transaction.amount, language),
            count: context.members.length,
          })}
        </p>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{t("contribution_details", "Contribution details")}</h2>
        </CardHeader>
        <CardContent>
          <SplitContributionForm action={action} context={context} translations={translations} />
        </CardContent>
      </Card>
    </div>
  );
}
