"use client";

import Link from "next/link";
import { useActionState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { CompanyResourceDetailPayload } from "@/types/xpense";

type Props = {
  action: (state: MutationState, data: FormData) => Promise<MutationState>;
  correctionAction: (state: MutationState, data: FormData) => Promise<MutationState>;
  reimbursement: NonNullable<CompanyResourceDetailPayload["reimbursement"]>;
  requestKey: string;
  today: string;
  translations?: TranslationMap;
};

export function CompanyReimbursementForm({ action, correctionAction, reimbursement, requestKey, today, translations }: Props) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [correctionState, correctAction, correcting] = useActionState(correctionAction, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  return (
    <div className="space-y-4">
      <p className="text-sm"><strong>{reimbursement.employee}</strong> · {t("company_reimbursement_outstanding", "Outstanding")}: {reimbursement.outstanding} €</p>
      {reimbursement.payments.length ? (
        <ul className="space-y-2">
          {reimbursement.payments.map((payment) => (
            <li key={payment.url} className="rounded border border-slate-200 p-3 text-sm">
              <Link href={payment.url} className="font-medium text-emerald-700 underline">{payment.amount} € · {payment.date}</Link>
              <span className="block text-slate-600">{[payment.account, payment.reference, payment.actor].filter(Boolean).join(" · ")}</span>
              {payment.correction ? (
                <p className="mt-2 text-amber-800">{t("company_reimbursement_corrected", "Corrected")}: {payment.correction.reason} · {payment.correction.actor} · {payment.correction.at}</p>
              ) : (
                <details className="mt-2">
                  <summary className="cursor-pointer text-rose-700">{t("company_reimbursement_correct", "Correct a mistaken entry")}</summary>
                  <form action={correctAction} className="mt-2 space-y-2">
                    <input type="hidden" name="payment_id" value={payment.id} />
                    <p className="text-xs">{t("company_reimbursement_correct_help", "This only corrects the records: it restores the account balance and the amount owed. It does not move money.")}</p>
                    <Input name="reason" maxLength={180} placeholder={t("company_reimbursement_correct_reason", "Reason for correction")} required />
                    <Button type="submit" variant="danger" disabled={correcting}>{t("company_reimbursement_correct", "Correct a mistaken entry")}</Button>
                  </form>
                </details>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {correctionState.status === "error" ? <p className="rounded bg-rose-50 p-3 text-sm text-rose-700">{correctionState.message}</p> : null}
      {reimbursement.canPay && reimbursement.bankAccounts.length ? (
        <form action={formAction} className="space-y-3">
          <input type="hidden" name="request_key" value={requestKey} />
          {state.status === "error" ? (
            <div className="rounded bg-rose-50 p-3 text-sm text-rose-700">
              <p>{state.message}</p>
              {Object.entries(state.fieldErrors || {}).map(([field, errors]) => (
                <p key={field}>{field}: {errors.join(" ")}</p>
              ))}
            </div>
          ) : null}
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-sm">{t("company_reimbursement_outstanding", "Amount")}
              <Input type="number" name="amount" min="0.01" max={reimbursement.outstanding} step="0.01" defaultValue={reimbursement.outstanding} required />
            </label>
            <label className="space-y-1 text-sm">{t("company_reimbursement_date", "Payment date")}
              <Input type="date" name="payment_date" defaultValue={today} max={today} required />
            </label>
            <label className="space-y-1 text-sm">{t("company_field_bank_account", "Bank account")}
              <select name="bank_account" required defaultValue="" className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm">
                <option value="">{t("company_select_optional", "Select an account")}</option>
                {reimbursement.bankAccounts.map((account) => <option key={account.id} value={account.id}>{account.label}</option>)}
              </select>
            </label>
            <label className="space-y-1 text-sm">{t("company_reimbursement_reference", "Payment reference (optional)")}
              <Input name="reference" maxLength={180} />
            </label>
          </div>
          <p className="text-xs text-slate-500">{t("company_reimbursement_help", "Record payments already made. This reduces the selected account balance and does not create another expense.")}</p>
          <Button disabled={pending}>{t("company_reimbursement_record", "Record reimbursement")}</Button>
        </form>
      ) : reimbursement.canPay ? (
        <Link href="/tracker/company/bank-accounts/add/" className="text-sm text-emerald-700 underline">{t("company_reimbursement_add_account", "Add a company bank account to record a reimbursement.")}</Link>
      ) : null}
    </div>
  );
}
