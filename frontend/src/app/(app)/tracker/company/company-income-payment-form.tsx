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
  const selectClass = "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";
  
  return <form action={formAction} className="mt-2 space-y-2" aria-label={label}>
    {/* First row: Date and Bank Account in a flex container */}
    <div className="grid grid-cols-2 gap-2 auto-rows-max">
      <label className="block space-y-1 text-xs font-medium text-slate-700">
        <span>{isIncome ? t("company_record_income_payment_date", "Receipt date") : t("company_field_payment_date", "Payment date")}</span>
        <Input type="date" name="payment_date" defaultValue={today} max={today} required />
      </label>
      {!record.payerEmployee ? <label className="block space-y-1 text-xs font-medium text-slate-700">
        <span>{t("company_field_bank_account", "Bank account")}</span>
        <select name="bank_account" defaultValue={record.bankAccountId || bankAccounts.find((account) => account.isDefault)?.id || (bankAccounts.length === 1 ? bankAccounts[0].id : "")} required className={selectClass}>
          <option value="">{t("company_select_bank_account", "Select a bank account")}</option>
          {bankAccounts.filter((account) => record.outstandingAmount == null || !record.bankAccountId || account.id === record.bankAccountId).map((account) => <option key={account.id} value={account.id}>{account.label}</option>)}
        </select>
      </label> : null}
      {/* Span both columns for button and partial checkbox below */}
      <div className="col-span-2 flex flex-wrap gap-4 items-center">
        <label className="flex items-center gap-2 text-xs text-slate-700">
          <input type="checkbox" name="partial_payment" checked={partial} onChange={(event) => setPartial(event.target.checked)} className="rounded w-4 h-4" />
          {t("company_partial_payment_option", "Partial payment")}
        </label>
        <Button size="sm" disabled={pending || (legacyPartial && !partial)} className="whitespace-nowrap">{partial ? t("company_register_payment", "Register payment") : label}</Button>
      </div>
    </div>
    
    {legacyPartial && !partial ? <p className="text-xs text-amber-800">{t("company_legacy_partial_prompt", "Select partial payment to specify the outstanding balance for this older movement.")}</p> : null}
    
    {partial && legacyPartial ? <div className="grid gap-2 sm:grid-cols-2">
      <label className="block space-y-1 text-xs font-medium text-slate-700">
        <span>{t("company_remaining_before_payment", "Outstanding before this payment")}</span>
        <Input type="number" name="remaining_before_payment" min="0.01" max={record.totalAmount} step="0.01" required />
      </label>
    </div> : null}
    
    {partial ? <div className="grid gap-2 sm:grid-cols-2">
      <label className="block space-y-1 text-xs font-medium text-slate-700">
        <span>{t("company_partial_payment_amount", "Amount to pay now")}</span>
        <Input type="number" name="settlement_amount" min="0.01" max={record.outstandingAmount || record.totalAmount} step="0.01" required />
      </label>
    </div> : null}
    
    {partial ? <p className="text-xs text-amber-800">{t("company_partial_payment_limitations", "Installments must use the same account.")}</p> : null}
    
    {!record.payerEmployee && !bankAccounts.length ? <p className="text-xs text-rose-700">{t("company_no_bank_accounts_yet", "No bank accounts yet.")}</p> : null}
    {state.status === "error" ? <p role="alert" className="text-xs text-rose-700">{state.message}</p> : null}
  </form>;
}
