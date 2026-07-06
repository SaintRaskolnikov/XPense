"use client";

import Link from "next/link";
import { useActionState } from "react";
import { Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PersonalQrTools } from "@/app/(app)/tracker/personal-qr-tools";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import type { Choice, TeamSummary, TransactionPayload } from "@/types/xpense";

type TransactionFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  categoryChoices: Choice[];
  transactionTypeChoices: Choice[];
  teams: TeamSummary[];
  transaction?: TransactionPayload;
  preselectedTeamId?: string;
  submitLabel: string;
};

function fieldError(state: MutationState, name: string) {
  return state.fieldErrors?.[name]?.[0] || null;
}

const selectClass =
  "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

export function TransactionForm({
  action,
  categoryChoices,
  transactionTypeChoices,
  teams,
  transaction,
  preselectedTeamId,
  submitLabel,
}: TransactionFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);

  return (
    <form action={formAction} className="space-y-5">
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}
      {!transaction ? <PersonalQrTools /> : null}
      <div className="grid gap-4 md:grid-cols-2">
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Description</span>
          <Input name="description" defaultValue={transaction?.description} required />
          {fieldError(state, "description") ? (
            <span className="text-xs text-rose-600">{fieldError(state, "description")}</span>
          ) : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Amount</span>
          <Input name="amount" type="number" step="0.01" min="0" defaultValue={transaction?.amount} required />
          {fieldError(state, "amount") ? <span className="text-xs text-rose-600">{fieldError(state, "amount")}</span> : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Category</span>
          <select name="category" defaultValue={transaction?.category || categoryChoices[0]?.code} className={selectClass} required>
            {categoryChoices.map((choice) => (
              <option key={choice.code} value={choice.code}>
                {choice.label}
              </option>
            ))}
          </select>
          {fieldError(state, "category") ? (
            <span className="text-xs text-rose-600">{fieldError(state, "category")}</span>
          ) : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Type</span>
          <select name="transaction_type" defaultValue={transaction?.transactionType || "expense"} className={selectClass} required>
            {transactionTypeChoices.map((choice) => (
              <option key={choice.code} value={choice.code}>
                {choice.label}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1.5 md:col-span-2">
          <span className="text-sm font-medium text-slate-700">Team split</span>
          <select name="team" defaultValue={String(transaction?.teamId || preselectedTeamId || "")} className={selectClass}>
            <option value="">Personal transaction</option>
            {teams.map((team) => (
              <option key={team.id} value={team.id}>
                {team.name} ({team.teamCode})
              </option>
            ))}
          </select>
          <span className="block text-xs text-slate-500">
            Choosing a team opens the split screen after the transaction is saved.
          </span>
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button disabled={pending}>
          <Save className="h-4 w-4" />
          {pending ? "Saving" : submitLabel}
        </Button>
        <Button asChild variant="secondary">
          <Link href="/tracker/dashboard/">Cancel</Link>
        </Button>
      </div>
    </form>
  );
}
