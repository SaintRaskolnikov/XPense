"use client";

import { useActionState } from "react";
import { Calculator } from "lucide-react";
import { Button } from "@/components/ui/button";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";

type MileageMapGeneratorProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  year: number;
  month: number;
  translations?: TranslationMap;
};

export function MileageMapGenerator({
  action,
  year,
  month,
  translations,
}: MileageMapGeneratorProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-2">
      <input type="hidden" name="year" value={year} />
      <input type="hidden" name="month" value={month} />
      {state.status !== "idle" ? (
        <p
          role="status"
          className={`rounded-md px-3 py-2 text-sm ${
            state.status === "error"
              ? "border border-rose-200 bg-rose-50 text-rose-700"
              : "border border-emerald-200 bg-emerald-50 text-emerald-700"
          }`}
        >
          {state.message}
        </p>
      ) : null}
      <Button type="submit" variant="secondary" disabled={pending}>
        <Calculator className={`h-4 w-4${pending ? " animate-pulse" : ""}`} />
        {pending
          ? t("company_mileage_generating", "Generating...")
          : t("company_mileage_generate_monthly", "Generate monthly mileage map")}
      </Button>
    </form>
  );
}
