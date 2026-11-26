"use client";

import { useActionState } from "react";
import { Button } from "@/components/ui/button";
import { initialMutationState } from "@/lib/django/mutation-state";
import { selectCompanyAction } from "./company-actions";

type Props = {
  companies: Array<{ id: number; displayName: string }>;
  selected: number;
  label: string;
  activeLabel: string;
  submitLabel: string;
};

export function CompanySelector({ companies, selected, label, activeLabel, submitLabel }: Props) {
  const [state, action, pending] = useActionState(selectCompanyAction, initialMutationState);
  return (
    <form action={action} className="flex flex-wrap items-center gap-2 rounded-md">
      <p className="text-sm text-emerald-950">{activeLabel}: <strong>{companies.find((company) => company.id === selected)?.displayName}</strong></p>
      <label className="grid gap-1 text-xs font-medium text-emerald-950 sm:flex sm:items-center sm:gap-2">
        {label}
        <select key={selected} name="profileId" defaultValue={String(selected)} className="h-9 max-w-full rounded-md border border-emerald-300 bg-white px-3 text-sm text-slate-950">
          {companies.map((company) => <option key={company.id} value={company.id}>{company.displayName} (#{company.id})</option>)}
        </select>
      </label>
      <Button size="sm" variant="secondary" disabled={pending}>{submitLabel}</Button>
      {state.status === "error" ? <p role="alert" className="w-full text-sm text-rose-700">{state.message}</p> : null}
    </form>
  );
}
