"use client";

import { useActionState, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { CompanyBankAccount, CompanyRecord } from "@/types/xpense";

type Action = (state: MutationState, formData: FormData) => Promise<MutationState>;

export function CompanyIncomePaymentForm({ action, today, translations, record, bankAccounts = [] }: {
  action: Action;
  today: string;
  translations?: TranslationMap;
  record: CompanyRecord;
  bankAccounts?: CompanyBankAccount[];
}) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [partial, setPartial] = useState(false);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const isIncome = record.recordType === "income";
  const legacyPartial = record.paymentStatus === "partial" && record.outstandingAmount == null;
  const label = isIncome ? t("company_service_mark_received", "Mark as received") : t("company_mark_paid", "Mark as paid");
  return <form action={formAction} className="flex w-full flex-wrap items-end gap-2 border-t border-amber-200 pt-3" aria-label={label}>
    <label className="min-w-0 space-y-1 text-xs text-slate-600 sm:w-52">
      <span className="block">{isIncome ? t("company_record_income_payment_date", "Receipt date") : t("company_field_payment_date", "Payment date")}</span>
      <Input type="date" name="payment_date" defaultValue={today} max={today} required className="h-9" />
    </label>
    {!record.payerEmployee ? <label className="space-y-1 text-xs text-slate-600">
      <span className="block">{t("company_field_bank_account", "Bank account")}</span>
      <select name="bank_account" defaultValue={record.bankAccountId || bankAccounts.find((account) => account.isDefault)?.id || (bankAccounts.length === 1 ? bankAccounts[0].id : "")} required className="h-9 rounded-md border border-slate-300 bg-white px-2">
        <option value="">{t("company_select_bank_account", "Select a bank account")}</option>
        {bankAccounts.filter((account) => record.outstandingAmount == null || !record.bankAccountId || account.id === record.bankAccountId).map((account) => <option key={account.id} value={account.id}>{account.label}</option>)}
      </select>
    </label> : null}
    {!record.payerEmployee ? <label className="flex items-center gap-2 pb-2 text-xs text-slate-700">
      <input type="checkbox" name="partial_payment" checked={partial} onChange={(event) => setPartial(event.target.checked)} />
      {t("company_partial_payment_option", "Partial payment")}
    </label> : null}
    {legacyPartial && !partial ? <p className="w-full text-xs text-amber-800">{t("company_legacy_partial_prompt", "Select partial payment to specify the outstanding balance for this older movement.")}</p> : null}
    {partial && legacyPartial ? <label className="space-y-1 text-xs text-slate-600">
      <span className="block">{t("company_remaining_before_payment", "Outstanding before this payment")}</span>
      <Input type="number" name="remaining_before_payment" min="0.01" max={record.totalAmount} step="0.01" required className="h-9 w-36" />
    </label> : null}
    {partial ? <label className="space-y-1 text-xs text-slate-600">
      <span className="block">{t("company_partial_payment_amount", "Amount to pay now")}</span>
      <Input type="number" name="settlement_amount" min="0.01" max={record.outstandingAmount || record.totalAmount} step="0.01" required className="h-9 w-36" />
    </label> : null}
    {partial ? <p className="w-full text-xs text-amber-800">{t("company_partial_payment_limitations", "Installments must use the same account and cannot yet be reconciled with bank statement lines.")}</p> : null}
    {!record.payerEmployee && !bankAccounts.length ? <p className="w-full text-xs text-rose-700">{t("company_no_bank_accounts_yet", "No bank accounts yet.")}</p> : null}
    <Button size="sm" disabled={pending || (legacyPartial && !partial)} className="shrink-0">{partial ? t("company_register_payment", "Register payment") : label}</Button>
    {state.status === "error" ? <p role="alert" className="w-full text-xs text-rose-700">{state.message}</p> : null}
  </form>;
}
