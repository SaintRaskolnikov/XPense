"use client";

import Link from "next/link";
import { useActionState } from "react";
import { Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import type { Choice, Subscription } from "@/types/xpense";

type SubscriptionFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  categoryChoices: Choice[];
  periodicityChoices: Choice[];
  subscription?: Subscription;
  submitLabel: string;
};

function fieldError(state: MutationState, name: string) {
  return state.fieldErrors?.[name]?.[0] || null;
}

export function SubscriptionForm({
  action,
  categoryChoices,
  periodicityChoices,
  subscription,
  submitLabel,
}: SubscriptionFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);

  return (
    <form action={formAction} className="space-y-5">
      {subscription ? <input type="hidden" name="subscription_id" value={subscription.id} /> : null}
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}
      <div className="grid gap-4 md:grid-cols-2">
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Name</span>
          <Input name="name" defaultValue={subscription?.name} required />
          {fieldError(state, "name") ? <span className="text-xs text-rose-600">{fieldError(state, "name")}</span> : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Amount</span>
          <Input name="amount" type="number" step="0.01" min="0" defaultValue={subscription?.amount} required />
          {fieldError(state, "amount") ? (
            <span className="text-xs text-rose-600">{fieldError(state, "amount")}</span>
          ) : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Category</span>
          <select
            name="category"
            defaultValue={subscription?.category || categoryChoices[0]?.code}
            className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
            required
          >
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
          <span className="text-sm font-medium text-slate-700">Periodicity</span>
          <select
            name="periodicity"
            defaultValue={subscription?.periodicity || "monthly"}
            className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
            required
          >
            {periodicityChoices.map((choice) => (
              <option key={choice.code} value={choice.code}>
                {choice.label}
              </option>
            ))}
          </select>
          {fieldError(state, "periodicity") ? (
            <span className="text-xs text-rose-600">{fieldError(state, "periodicity")}</span>
          ) : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Start date</span>
          <Input name="start_date" type="date" defaultValue={subscription?.startDate} required />
          {fieldError(state, "start_date") ? (
            <span className="text-xs text-rose-600">{fieldError(state, "start_date")}</span>
          ) : null}
        </label>
        <label className="flex h-11 items-center gap-3 self-end rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700">
          <input name="is_active" type="checkbox" defaultChecked={subscription?.isActive ?? true} className="h-4 w-4" />
          Active
        </label>
      </div>
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">Description</span>
        <textarea
          name="description"
          defaultValue={subscription?.description}
          rows={4}
          className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
        />
        {fieldError(state, "description") ? (
          <span className="text-xs text-rose-600">{fieldError(state, "description")}</span>
        ) : null}
      </label>
      <div className="flex flex-wrap gap-2">
        <Button disabled={pending}>
          <Save className="h-4 w-4" />
          {pending ? "Saving" : submitLabel}
        </Button>
        <Button asChild variant="secondary">
          <Link href="/tracker/subscriptions/">Cancel</Link>
        </Button>
      </div>
    </form>
  );
}
