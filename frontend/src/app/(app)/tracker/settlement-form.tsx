"use client";

import { useActionState } from "react";
import { HandCoins } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { SettlementPlanItem, SimpleUser } from "@/types/xpense";

type SettlementFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  members: SimpleUser[];
  outgoing: SettlementPlanItem[];
  translations?: TranslationMap;
};

export function SettlementForm({ action, members, outgoing, translations }: SettlementFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-3">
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
      <select
        name="to_user"
        className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
        required
      >
        <option value="">{t("team_choose_teammate", "Choose teammate")}</option>
        {members.map((member) => (
          <option key={member.id} value={member.id}>
            {member.username}
          </option>
        ))}
      </select>
      <Input name="amount" type="number" step="0.01" min="0.01" placeholder={outgoing[0]?.amount || "0.00"} required />
      <Input name="note" placeholder={t("note", "Note")} />
      <Button disabled={pending}>
        <HandCoins className="h-4 w-4" />
        {pending ? t("team_recording_payment", "Recording") : t("team_record_payment", "Record payment")}
      </Button>
    </form>
  );
}
