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
  sharedSessionHelp: string;
  submitLabel: string;
};

export function CompanySelector({ companies, selected, label, activeLabel, sharedSessionHelp, submitLabel }: Props) {
  const [state, action, pending] = useActionState(selectCompanyAction, initialMutationState);
  return (
    <form action={action} className="flex flex-wrap items-end gap-2 rounded-md border border-slate-200 bg-white p-3">
      <p className="w-full text-sm text-slate-700">{activeLabel}: <strong>{companies.find((company) => company.id === selected)?.displayName} (#{selected})</strong></p>
      <label className="grid gap-1 text-sm font-medium">
        {label}
        <select key={selected} name="profileId" defaultValue={String(selected)} className="h-10 rounded-md border border-slate-200 bg-white px-3">
          {companies.map((company) => <option key={company.id} value={company.id}>{company.displayName} (#{company.id})</option>)}
        </select>
      </label>
      <Button variant="secondary" disabled={pending}>{submitLabel}</Button>
      <p className="w-full text-xs text-slate-600">{sharedSessionHelp}</p>
      {state.status === "error" ? <p role="alert" className="text-sm text-rose-700">{state.message}</p> : null}
    </form>
  );
}
