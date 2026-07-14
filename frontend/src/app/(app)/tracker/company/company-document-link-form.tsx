"use client";

import { useActionState } from "react";
import { Link2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { CompanyDocumentLinkingPayload } from "@/types/xpense";

type CompanyDocumentLinkFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  linking: CompanyDocumentLinkingPayload;
  translations?: TranslationMap;
};

const selectClass =
  "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

export function CompanyDocumentLinkForm({ action, linking, translations }: CompanyDocumentLinkFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-4">
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}
      {state.status === "success" ? (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
          {state.message}
        </div>
      ) : null}

      <div className="grid gap-4 md:grid-cols-2">
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">
            {t("company_tabs_records", "Records")}
          </span>
          <select name="record_id" className={selectClass}>
            <option value="">{t("company_select_optional", "Select...")}</option>
            {linking.records.map((record) => (
              <option key={record.id} value={record.id}>
                {record.label}
              </option>
            ))}
          </select>
        </label>

        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">
            {t("company_tax_obligation", "Fiscal obligation")}
          </span>
          <select name="obligation_id" className={selectClass}>
            <option value="">{t("company_select_optional", "Select...")}</option>
            {linking.obligations.map((obligation) => (
              <option key={obligation.id} value={obligation.id}>
                {obligation.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <Button disabled={pending}>
        <Link2 className="h-4 w-4" />
        {pending ? t("saving", "Saving") : t("company_link", "Link")}
      </Button>
    </form>
  );
}
