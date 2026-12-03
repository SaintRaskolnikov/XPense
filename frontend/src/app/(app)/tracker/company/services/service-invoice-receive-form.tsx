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
  const [isPartial, setIsPartial] = React.useState(false);

  return (
    <form action={action} className="space-y-2">
      {state.status === "error" ? <p role="alert" className="text-rose-700">{state.message}</p> : null}
      <p className="text-sm text-slate-600">
        {t("company_service_direct_receipt_help", "Register the net amount received in the selected account. Tax amounts must match the configured rates.")}
      </p>
      <div className="grid gap-2 sm:grid-cols-3">
        <label className="block space-y-1 text-sm">
          {t("company_record_income_payment_date", "Payment date")}
          <Input type="date" name="payment_date" max={today} defaultValue={today} required />
        </label>
        <label className="block space-y-1 text-sm">
          {t("company_record_income_bank_account", "Account")}
          <select className="block w-full rounded border border-slate-300 px-2 py-1 text-sm" name="bank_account" defaultValue="" required>
            <option value="">{t("company_service_select", "Select")}</option>
            {accounts.map((account) => (
              <option key={account.id} value={account.id}>
                {account.label}
              </option>
            ))}
          </select>
        </label>
        {invoice.needsServiceKind ? (
          <label className="block space-y-1 text-sm">
            {t("company_field_service_kind", "Service type")}
            <select className="block w-full rounded border border-slate-300 px-2 py-1 text-sm" name="service_kind" defaultValue="" required>
              <option value="">{t("company_service_select", "Select")}</option>
              {serviceKinds.filter((kind) => kind.code).map((kind) => (
                <option key={kind.code} value={kind.code}>
                  {kind.label}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" name="partial_payment" checked={isPartial} onChange={(e) => setIsPartial(e.target.checked)} />
        {t("company_income_payment_partial", "Partial payment")}
      </label>
      {isPartial ? (
        <label className="block space-y-1 text-sm">
          {t("company_income_payment_amount", "Amount")}
          <Input type="number" name="settlement_amount" step="0.01" min="0.01" placeholder="0.00" required />
        </label>
      ) : null}
      <Button size="sm" disabled={pending}>
        {t("company_service_confirm_received", "Confirm receipt and create movement")}
      </Button>
    </form>
  );
}
