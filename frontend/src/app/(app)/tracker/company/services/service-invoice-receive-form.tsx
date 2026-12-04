"use client";

import React, { useActionState, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { receiveServiceInvoice } from "./actions";
import { initialMutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";

type ServiceInvoice = {
  id: number;
  counterpartyId: number;
  recordId: number | null;
  needsRemainingBeforePayment?: boolean;
};

type Account = { id: number; label: string };

export function ServiceInvoiceReceiveForm({
  invoice,
  accounts,
  serviceKinds,
  today,
  translations,
}: {
  invoice: ServiceInvoice;
  accounts: Account[];
  serviceKinds: { code: string; label: string }[];
  today: string;
  translations: TranslationMap;
}) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [state, action, pending] = useActionState(receiveServiceInvoice.bind(null, invoice.id), initialMutationState);
  const [isPartial, setIsPartial] = useState(false);
  const selectClass = "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

  return (
    <form action={action} className="space-y-2 mt-2">
      {state.status === "error" ? <p role="alert" className="text-rose-700 text-xs">{state.message}</p> : null}
      {!invoice.recordId ? <label className="block space-y-1">
        <span className="text-xs font-medium text-slate-700">{t("company_field_service_kind", "Service type")}</span>
        <select className={selectClass} name="service_kind" defaultValue="" required>
          <option value="">{t("company_service_select", "Select")}</option>
          {serviceKinds.filter((kind) => kind.code).map((kind) => <option key={kind.code} value={kind.code}>{kind.label}</option>)}
        </select>
      </label> : null}
      <div className="space-y-2">
        {/* First row: Date and Account */}
        <div className="flex gap-2">
          <label className="flex-1 block space-y-1">
            <span className="text-xs font-medium text-slate-700">{t("company_record_income_payment_date", "Payment date")}</span>
            <Input type="date" name="payment_date" max={today} defaultValue={today} required />
          </label>
          <label className="flex-1 block space-y-1">
            <span className="text-xs font-medium text-slate-700">{t("company_record_income_bank_account", "Account")}</span>
            <select className={selectClass} name="bank_account" defaultValue="" required>
              <option value="">{t("company_service_select", "Select")}</option>
              {accounts.map((account) => (
                <option key={account.id} value={account.id}>
                  {account.label}
                </option>
              ))}
            </select>
          </label>
          <div className="flex items-end">
            <Button size="sm" disabled={pending} className="whitespace-nowrap">
              {t("company_service_mark_received", "Mark as received")}
            </Button>
          </div>
        </div>
        {/* Second row: Checkbox and optional amount */}
        <div className="flex flex-wrap gap-4 text-xs">
          <label className="flex items-center gap-2">
            <input type="checkbox" name="partial_payment" checked={isPartial} onChange={(e) => setIsPartial(e.target.checked)} className="rounded w-4 h-4" />
            {t("company_income_payment_partial", "Partial payment")}
          </label>
          {isPartial ? (
            <label className="flex items-center gap-2">
              <span>{t("company_income_payment_amount", "Amount")}</span>
              <Input type="number" name="settlement_amount" step="0.01" min="0.01" placeholder="0.00" className="w-24" required />
            </label>
          ) : null}
          {invoice.needsRemainingBeforePayment ? (
            <label className="flex items-center gap-2">
              <span>{t("company_remaining_before_payment", "Outstanding before this payment")}</span>
              <Input type="number" name="remaining_before_payment" step="0.01" min="0.01" className="w-24" required />
            </label>
          ) : null}
        </div>
      </div>
    </form>
  );
}
