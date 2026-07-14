import { notFound, redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getTransaction } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { updateTransactionAction } from "@/app/(app)/tracker/transaction-actions";
import { TransactionForm } from "@/app/(app)/tracker/transaction-form";

type EditTransactionPageProps = {
  params: Promise<{ transactionHash: string }>;
};

export default async function EditTransactionPage({ params }: EditTransactionPageProps) {
  const { transactionHash } = await params;
  const [payload, bootstrap] = await Promise.all([getTransaction(transactionHash), getBootstrap()]);
  if (!payload) {
    redirect("/");
  }
  if (!payload.transaction) {
    notFound();
  }

  const action = updateTransactionAction.bind(null, transactionHash);
  const translations = bootstrap?.translations;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{translate(translations, "transactions", "Transactions")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{translate(translations, "edit_transaction", "Edit transaction")}</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.transaction.description}</h2>
        </CardHeader>
        <CardContent>
          <TransactionForm
            action={action}
            categoryChoices={payload.categoryChoices}
            transactionTypeChoices={payload.transactionTypeChoices}
            teams={payload.teams}
            transaction={payload.transaction}
            submitLabel={translate(translations, "save_changes", "Save changes")}
            translations={translations}
          />
        </CardContent>
      </Card>
    </div>
  );
}
