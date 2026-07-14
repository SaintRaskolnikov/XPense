"use client";

import { useActionState } from "react";
import { UserPlus } from "lucide-react";
import { registerAction, type AuthActionState } from "@/lib/django/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { translate, type TranslationMap } from "@/lib/i18n";

const initialState: AuthActionState = { status: "idle" };

function FieldError({ errors }: { errors?: string[] }) {
  if (!errors?.length) {
    return null;
  }
  return <p className="mt-1 text-xs text-rose-700">{errors.join(" ")}</p>;
}

type RegisterFormProps = {
  defaultLanguage?: string;
  translations?: TranslationMap;
};

export function RegisterForm({ defaultLanguage = "en", translations }: RegisterFormProps) {
  const [state, formAction, pending] = useActionState(registerAction, initialState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-4">
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="username">
          {t("username", "Username")}
        </label>
        <Input id="username" name="username" autoComplete="username" required />
        <FieldError errors={state.fieldErrors?.username} />
      </div>
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="email">
          {t("email_address", "Email")}
        </label>
        <Input id="email" name="email" type="email" autoComplete="email" required />
        <FieldError errors={state.fieldErrors?.email} />
      </div>
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="language">
          {t("language", "Language")}
        </label>
        <select
          id="language"
          name="language"
          className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
          defaultValue={defaultLanguage}
        >
          <option value="en">{t("language_english", "English")}</option>
          <option value="pt">{t("language_portuguese", "Portuguese")}</option>
          <option value="de">{t("language_german", "German")}</option>
          <option value="fr">{t("language_french", "French")}</option>
        </select>
      </div>
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="password">
          {t("password", "Password")}
        </label>
        <Input id="password" name="password" type="password" autoComplete="new-password" required />
        <FieldError errors={state.fieldErrors?.password} />
      </div>
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="password_confirm">
          {t("confirm_password", "Confirm password")}
        </label>
        <Input
          id="password_confirm"
          name="password_confirm"
          type="password"
          autoComplete="new-password"
          required
        />
        <FieldError errors={state.fieldErrors?.password_confirm} />
      </div>
      {state.status === "error" ? (
        <p className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </p>
      ) : null}
      <Button className="w-full" disabled={pending}>
        <UserPlus className="h-4 w-4" />
        {pending ? t("creating_account", "Creating account") : t("create_account", "Create account")}
      </Button>
    </form>
  );
}
