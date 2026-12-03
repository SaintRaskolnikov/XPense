"use client";

import React, { useActionState, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { receiveServiceInvoice } from "./actions";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";

type ServiceInvoice = {
  id: number;
  counterpartyId: number;
  recordId: number | null;
  needsServiceKind?: boolean;
};

type Account = { id: number; label: string };
type ServiceKind = { code: string; label: string };

export function ServiceInvoiceReceiveForm({
  invoice,
  accounts,
  serviceKinds,
  today,
  translations,
}: {
  invoice: ServiceInvoice;
  accounts: Account[];
  serviceKinds: ServiceKind[];
  today: string;
  translations: TranslationMap;
}) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [state, action, pending] = useActionState(receiveServiceInvoice.bind(null, invoice.id), initialMutationState);
  const [isPartial, setIsPartial] = useState(false);
  const selectClass = "h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

  return (
    <form action={action} className="space-y-2">
      {state.status === "error" ? <p role="alert" className="text-rose-700 text-xs">{state.message}</p> : null}
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <label className="block space-y-1 text-xs font-medium text-slate-700">
          {t("company_record_income_payment_date", "Payment date")}
          <Input type="date" name="payment_date" max={today} defaultValue={today} className="text-sm h-9" required />
        </label>
        <label className="block space-y-1 text-xs font-medium text-slate-700">
          {t("company_record_income_bank_account", "Account")}
          <select className={selectClass} name="bank_account" defaultValue="" required>
            <option value="">{t("company_service_select", "Select")}</option>
            {accounts.map((account) => (
              <option key={account.id} value={account.id}>
                {account.label}
              </option>
            ))}
          </select>
        </label>
        {invoice.needsServiceKind ? (
          <label className="block space-y-1 text-xs font-medium text-slate-700">
            {t("company_field_service_kind", "Service type")}
            <select className={selectClass} name="service_kind" defaultValue="" required>
              <option value="">{t("company_service_select", "Select")}</option>
              {serviceKinds.filter((kind) => kind.code).map((kind) => (
                <option key={kind.code} value={kind.code}>
                  {kind.label}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        <div className="flex items-end gap-2 pt-1">
          <Button size="sm" disabled={pending} className="w-full sm:w-auto">
            {t("company_service_mark_received", "Mark as received")}
          </Button>
        </div>
      </div>
      <div className="flex flex-wrap gap-4 text-xs pt-1">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={isPartial} onChange={(e) => setIsPartial(e.target.checked)} className="rounded w-4 h-4" />
          {t("company_income_payment_partial", "Partial payment")}
        </label>
        {isPartial ? (
          <label className="flex items-center gap-2">
            {t("company_income_payment_amount", "Amount")}
            <Input type="number" name="settlement_amount" step="0.01" min="0.01" placeholder="0.00" className="w-24 text-sm h-9" required />
          </label>
        ) : null}
      </div>
    </form>
  );
}
