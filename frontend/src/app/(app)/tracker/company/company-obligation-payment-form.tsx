"use client";

import { useActionState } from "react";
import { Banknote, CheckCircle2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { CompanyTaxObligationPaymentPayload } from "@/types/xpense";

type CompanyObligationPaymentFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  payment: CompanyTaxObligationPaymentPayload;
  translations?: TranslationMap;
};

export function CompanyObligationPaymentForm({ action, payment, translations }: CompanyObligationPaymentFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  if (!payment.canPay) {
    return (
      <div className="flex items-start gap-3 rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
        <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" />
        <div>
          <strong className="block">{t("company_obligation_paid", "Obligation paid and outgoing movement created.")}</strong>
          {payment.paymentRecord ? (
            <a className="mt-1 block underline" href={payment.paymentRecord.url}>
              {t("company_open_record", "Open movement")}
            </a>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <form action={formAction} className="space-y-4">
      {state.status === "error" ? (
        <p className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{state.message}</p>
      ) : null}
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
        <label className="min-w-0 space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("company_field_bank_account", "Bank account")}</span>
          <select
            name="bank_account"
            defaultValue=""
            className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
          >
            <option value="">{t("company_bank_no_specific_account", "No specific account")}</option>
            {payment.bankAccounts.map((account) => (
              <option key={account.id} value={account.id}>
                {account.label} · {account.currentBalance}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" disabled={pending}>
          <Banknote className="h-4 w-4" />
          {pending ? t("loading", "Loading...") : t("company_pay_obligation", "Pay obligation")}
        </Button>
      </div>
      <p className="text-xs text-slate-500">
        {t("company_obligation_payment_help", "This creates a paid outgoing tax movement and removes the obligation from future payment totals.")}
      </p>
    </form>
  );
}
