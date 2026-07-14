"use client";

import Link from "next/link";
import { useActionState, useMemo, useState } from "react";
import { Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { formatTranslation, translate, type TranslationMap } from "@/lib/i18n";
import type { SplitContextPayload } from "@/types/xpense";

type SplitContributionFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  context: SplitContextPayload;
  translations?: TranslationMap;
};

const selectClass =
  "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

export function SplitContributionForm({ action, context, translations }: SplitContributionFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [mode, setMode] = useState("equal");
  const equalShare = useMemo(() => context.amountPerMember, [context.amountPerMember]);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-5">
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}
      <div className="grid gap-4 md:grid-cols-3">
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("split_mode", "Split mode")}</span>
          <select name="split_mode" value={mode} onChange={(event) => setMode(event.target.value)} className={selectClass}>
            {context.splitModes.map((choice) => (
              <option key={choice.code} value={choice.code}>
                {choice.label}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("paid_by", "Paid by")}</span>
          <select name="payer_id" defaultValue={String(context.defaultPayerId)} className={selectClass}>
            {context.members.map((member) => (
              <option key={member.id} value={member.id}>
                {member.username}
              </option>
            ))}
          </select>
        </label>
        <label className="flex h-11 items-center gap-3 self-end rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700">
          <input name="include_payer_in_split" type="checkbox" defaultChecked className="h-4 w-4" />
          {t("include_payer", "Include payer")}
        </label>
      </div>

      <div className="overflow-hidden rounded-md border border-slate-200 bg-white">
        <div className="grid grid-cols-[1fr_160px] gap-3 border-b border-slate-100 px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
          <span>{t("member", "Member")}</span>
          <span>{mode === "percentage" ? t("percent", "Percent") : mode === "shares" ? t("shares", "Shares") : t("amount", "Amount")}</span>
        </div>
        {context.members.map((member) => {
          const existing = context.contributions.find((row) => row.user.id === member.id);
          const amountDefault = existing?.amount || equalShare;
          return (
            <div key={member.id} className="grid grid-cols-[1fr_160px] items-center gap-3 border-b border-slate-100 px-4 py-3 last:border-b-0">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-950">{member.username}</p>
                {existing?.paid ? <p className="text-xs text-emerald-700">{t("current_payer", "Current payer")}</p> : null}
              </div>
              {mode === "equal" ? (
                <Input
                  value={equalShare}
                  readOnly
                  aria-label={formatTranslation(translations, "equal_amount_for_user", "{user} equal amount", {
                    user: member.username,
                  })}
                />
              ) : null}
              {mode === "exact" ? (
                <Input name={`amount_${member.id}`} type="number" step="0.01" min="0" defaultValue={amountDefault} />
              ) : null}
              {mode === "percentage" ? (
                <Input name={`percentage_${member.id}`} type="number" step="0.01" min="0" defaultValue="" />
              ) : null}
              {mode === "shares" ? (
                <Input name={`share_${member.id}`} type="number" step="0.01" min="0" defaultValue="1" />
              ) : null}
            </div>
          );
        })}
      </div>

      <div className="flex flex-wrap gap-2">
        <Button disabled={pending}>
          <Save className="h-4 w-4" />
          {pending ? t("saving_split", "Saving split") : t("save_split", "Save split")}
        </Button>
        <Button asChild variant="secondary">
          <Link href="/tracker/dashboard/">{t("cancel", "Cancel")}</Link>
        </Button>
      </div>
    </form>
  );
}
