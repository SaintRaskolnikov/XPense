"use client";

import { useActionState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";

type Action = (state: MutationState, formData: FormData) => Promise<MutationState>;

export function CompanyIncomePaymentForm({ action, today, translations }: {
  action: Action;
  today: string;
  translations?: TranslationMap;
}) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return <form action={formAction} className="grid w-full grid-cols-[minmax(0,1fr)_auto] items-end gap-2 border-t border-amber-200 pt-3 sm:flex sm:justify-end" aria-label={t("company_service_mark_received", "Mark as received")}>
    <label className="min-w-0 space-y-1 text-xs text-slate-600 sm:w-52">
      <span className="block">{t("company_record_income_payment_date", "Receipt date")}</span>
      <Input type="date" name="payment_date" defaultValue={today} max={today} required className="h-9" />
    </label>
    <Button size="sm" disabled={pending} className="shrink-0">{t("company_service_mark_received", "Mark as received")}</Button>
    {state.status === "error" ? <p role="alert" className="col-span-full text-xs text-rose-700 sm:basis-full">{state.message}</p> : null}
  </form>;
}
