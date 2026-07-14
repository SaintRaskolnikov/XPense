"use client";

import Link from "next/link";
import { useActionState } from "react";
import { Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { TeamSummary } from "@/types/xpense";

type TeamFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  team?: TeamSummary;
  pictureChoices?: string[];
  submitLabel: string;
  translations?: TranslationMap;
};

export function TeamForm({ action, team, pictureChoices = [], submitLabel, translations }: TeamFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-5">
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">{t("team_name", "Team name")}</span>
        <Input name="name" defaultValue={team?.name} required />
      </label>
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">{t("description", "Description")}</span>
        <textarea
          name="description"
          defaultValue={team?.description}
          rows={4}
          className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
          required
        />
      </label>
      {pictureChoices.length ? (
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("team_picture", "Picture")}</span>
          <select
            name="selected_team_picture"
            defaultValue={team?.pictureUrl || ""}
            className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
          >
            <option value="">{t("default_profile_picture", "Default picture")}</option>
            {pictureChoices.map((url) => (
              <option key={url} value={url}>
                {url.split("/").pop()}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button disabled={pending}>
          <Save className="h-4 w-4" />
          {pending ? t("saving", "Saving") : submitLabel}
        </Button>
        <Button asChild variant="secondary">
          <Link href="/team/list/">{t("cancel", "Cancel")}</Link>
        </Button>
      </div>
    </form>
  );
}
