import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { CircleMinus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getContribution } from "@/lib/django/bootstrap";
import { excludeContributionAction } from "@/app/(app)/tracker/transaction-actions";
import { money } from "@/lib/xpense-format";

type ExcludeContributionPageProps = {
  params: Promise<{ contributionId: string }>;
};

export default async function ExcludeContributionPage({ params }: ExcludeContributionPageProps) {
  const { contributionId } = await params;
  const payload = await getContribution(contributionId);
  if (!payload) {
    redirect("/");
  }
  if (!payload.contribution) {
    notFound();
  }
  const action = excludeContributionAction.bind(null, Number(contributionId));

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">Contribution</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Exclude from dashboard</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.contribution.description}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-600">
            This hides {money(payload.contribution.amount)} from your personal dashboard while keeping the team record intact.
          </p>
          <form action={action} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <CircleMinus className="h-4 w-4" />
              Exclude
            </Button>
            <Button asChild variant="secondary">
              <Link href="/tracker/dashboard/">Cancel</Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
