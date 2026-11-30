"use client";

import { useActionState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState } from "@/lib/django/mutation-state";
import type { TranslationMap } from "@/lib/i18n";
import { translate } from "@/lib/i18n";
import { addInvestmentContributionAction } from "../investment-actions";

export function InvestmentContributionForm({ investmentId, today, translations }: {
  investmentId: number;
  today: string;
  translations: TranslationMap;
}) {
  const [state, action, pending] = useActionState(
    addInvestmentContributionAction.bind(null, investmentId),
    initialMutationState,
  );
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={action} className="mt-3 grid gap-3 rounded-md border border-slate-200 bg-slate-50 p-3 sm:grid-cols-2 sm:items-end">
      {state.status === "error" ? <p role="alert" className="text-sm text-rose-700 sm:col-span-3">{state.message}</p> : null}
      <label className="space-y-1 text-sm">
        <span>{t("investments_contribution_amount", "Reinforcement amount")}</span>
        <Input name="amount" type="number" min="0.01" step="0.01" required />
      </label>
      <label className="space-y-1 text-sm">
        <span>{t("date", "Date")}</span>
        <Input name="contribution_date" type="date" max={today} defaultValue={today} required />
      </label>
      <Button className="sm:col-span-2" disabled={pending}>{pending ? t("saving", "Saving") : t("investments_add_contribution", "Add reinforcement")}</Button>
    </form>
  );
}
