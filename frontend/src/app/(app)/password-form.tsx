"use client";

import { useActionState } from "react";
import { KeyRound } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";

type PasswordFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  translations?: TranslationMap;
};

export function PasswordForm({ action, translations }: PasswordFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-5">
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
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">{t("old_password_label", "Old password")}</span>
        <Input name="old_password" type="password" required />
      </label>
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">{t("new_password_label", "New password")}</span>
        <Input name="new_password" type="password" required />
      </label>
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">{t("confirm_new_password_label", "Confirm new password")}</span>
        <Input name="new_password_confirm" type="password" required />
      </label>
      <Button disabled={pending}>
        <KeyRound className="h-4 w-4" />
        {pending ? t("updating", "Updating") : t("update_password_button", "Update password")}
      </Button>
    </form>
  );
}
