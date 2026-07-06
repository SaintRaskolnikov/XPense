import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getTransactionOptions } from "@/lib/django/bootstrap";
import { createTransactionAction } from "@/app/(app)/tracker/transaction-actions";
import { TransactionForm } from "@/app/(app)/tracker/transaction-form";

type AddTransactionPageProps = {
  searchParams: Promise<{ team?: string }>;
};

export default async function AddTransactionPage({ searchParams }: AddTransactionPageProps) {
  const [options, params] = await Promise.all([getTransactionOptions(), searchParams]);
  if (!options) {
    redirect("/");
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Transactions</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Add transaction</h1>
        <p className="mt-2 text-sm text-slate-600">Record personal money movement or start a team split.</p>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Details</h2>
        </CardHeader>
        <CardContent>
          <TransactionForm
            action={createTransactionAction}
            categoryChoices={options.categoryChoices}
            transactionTypeChoices={options.transactionTypeChoices}
            teams={options.teams}
            preselectedTeamId={params.team}
            submitLabel="Create transaction"
          />
        </CardContent>
      </Card>
    </div>
  );
}
