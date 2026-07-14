"use client";

import { useActionState } from "react";
import { FilePlus2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";

type SeedObligationsFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  year: number;
  month: number;
  translations?: TranslationMap;
};

export function SeedObligationsForm({ action, year, month, translations }: SeedObligationsFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-4">
      <input type="hidden" name="year" value={year} />
      <input type="hidden" name="month" value={month} />
      {state.status !== "idle" ? (
        <p className={`rounded-md px-3 py-2 text-sm ${state.status === "error" ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700"}`}>
          {state.message}
        </p>
      ) : null}
      <Button disabled={pending}>
        <FilePlus2 className={`h-4 w-4 ${pending ? "animate-pulse" : ""}`} />
        {pending ? t("saving", "Saving") : t("company_fiscal_seed", "Generate obligations")}
      </Button>
    </form>
  );
}
