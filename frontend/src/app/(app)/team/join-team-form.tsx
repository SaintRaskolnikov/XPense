"use client";

import { useActionState } from "react";
import { LogIn } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";

type JoinTeamFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  translations?: TranslationMap;
};

export function JoinTeamForm({ action, translations }: JoinTeamFormProps) {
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
        <span className="text-sm font-medium text-slate-700">{t("team_code", "Team code")}</span>
        <Input name="team_code" maxLength={6} minLength={6} required className="uppercase" />
      </label>
      <Button disabled={pending}>
        <LogIn className="h-4 w-4" />
        {pending ? t("team_joining", "Joining") : t("join_team", "Join team")}
      </Button>
    </form>
  );
}
