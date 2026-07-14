import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getTransaction } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { deleteTransactionAction } from "@/app/(app)/tracker/transaction-actions";

function money(value: string, language = "en") {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  return new Intl.NumberFormat(language === "pt" ? "pt-PT" : "en", { style: "currency", currency: "EUR" }).format(number);
}

type DeleteTransactionPageProps = {
  params: Promise<{ transactionHash: string }>;
};

export default async function DeleteTransactionPage({ params }: DeleteTransactionPageProps) {
  const { transactionHash } = await params;
  const [payload, bootstrap] = await Promise.all([getTransaction(transactionHash), getBootstrap()]);
  if (!payload) {
    redirect("/");
  }
  if (!payload.transaction) {
    notFound();
  }
  const action = deleteTransactionAction.bind(null, transactionHash);
  const translations = bootstrap?.translations;
  const language = bootstrap?.user.language || "en";

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">{translate(translations, "delete_transaction", "Delete transaction")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{translate(translations, "confirm_deletion", "Confirm deletion")}</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.transaction.description}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-600">
            {translate(translations, "delete_transaction_removes", "This removes")} {money(payload.transaction.amount, language)} {translate(translations, "delete_transaction_from_history", "from your tracker history.")}
          </p>
          <form action={action} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <Trash2 className="h-4 w-4" />
              {translate(translations, "delete", "Delete")}
            </Button>
            <Button asChild variant="secondary">
              <Link href="/tracker/dashboard/">{translate(translations, "cancel", "Cancel")}</Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
