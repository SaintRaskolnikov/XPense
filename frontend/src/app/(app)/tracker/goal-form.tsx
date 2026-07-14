"use client";

import Link from "next/link";
import { useActionState } from "react";
import { Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { Choice, Goal } from "@/types/xpense";

type GoalFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  categoryChoices: Choice[];
  goal?: Goal;
  submitLabel: string;
  translations?: TranslationMap;
};

function fieldError(state: MutationState, name: string) {
  return state.fieldErrors?.[name]?.[0] || null;
}

export function GoalForm({ action, categoryChoices, goal, submitLabel, translations }: GoalFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-5">
      {goal ? <input type="hidden" name="goal_id" value={goal.id} /> : null}
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}
      <div className="grid gap-4 md:grid-cols-2">
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("name", "Name")}</span>
          <Input name="name" defaultValue={goal?.name} required />
          {fieldError(state, "name") ? <span className="text-xs text-rose-600">{fieldError(state, "name")}</span> : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("category", "Category")}</span>
          <select
            name="category"
            defaultValue={goal?.category || categoryChoices[0]?.code}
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
          <span className="text-sm font-medium text-slate-700">{t("target_amount", "Target amount")}</span>
          <Input name="target_amount" type="number" step="0.01" min="0.01" defaultValue={goal?.targetAmount} required />
          {fieldError(state, "target_amount") ? (
            <span className="text-xs text-rose-600">{fieldError(state, "target_amount")}</span>
          ) : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("current_amount", "Current amount")}</span>
          <Input name="current_amount" type="number" step="0.01" min="0" defaultValue={goal?.currentAmount || "0.00"} required />
          {fieldError(state, "current_amount") ? (
            <span className="text-xs text-rose-600">{fieldError(state, "current_amount")}</span>
          ) : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("target_date", "Target date")}</span>
          <Input name="target_date" type="date" defaultValue={goal?.targetDate} required />
          {fieldError(state, "target_date") ? (
            <span className="text-xs text-rose-600">{fieldError(state, "target_date")}</span>
          ) : null}
        </label>
        <label className="flex h-11 items-center gap-3 self-end rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700">
          <input name="is_completed" type="checkbox" defaultChecked={goal?.isCompleted ?? false} className="h-4 w-4" />
          {t("completed_label", "Completed")}
        </label>
      </div>
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">{t("description", "Description")}</span>
        <textarea
          name="description"
          defaultValue={goal?.description}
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
          {pending ? t("saving", "Saving") : submitLabel}
        </Button>
        <Button asChild variant="secondary">
          <Link href="/tracker/goals-progress/">{t("cancel", "Cancel")}</Link>
        </Button>
      </div>
    </form>
  );
}
