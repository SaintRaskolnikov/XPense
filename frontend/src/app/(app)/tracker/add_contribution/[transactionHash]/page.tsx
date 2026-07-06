import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getSplitContext } from "@/lib/django/bootstrap";
import { submitSplitAction } from "@/app/(app)/tracker/transaction-actions";
import { SplitContributionForm } from "@/app/(app)/tracker/split-contribution-form";
import { money } from "@/lib/xpense-format";

type AddContributionPageProps = {
  params: Promise<{ transactionHash: string }>;
};

export default async function AddContributionPage({ params }: AddContributionPageProps) {
  const { transactionHash } = await params;
  const context = await getSplitContext(transactionHash);
  if (!context) {
    redirect("/");
  }
  const action = submitSplitAction.bind(null, transactionHash);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Team split</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
          Split {context.transaction.description}
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          {money(context.transaction.amount)} across {context.members.length} members.
        </p>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Contribution details</h2>
        </CardHeader>
        <CardContent>
          <SplitContributionForm action={action} context={context} />
        </CardContent>
      </Card>
    </div>
  );
}
