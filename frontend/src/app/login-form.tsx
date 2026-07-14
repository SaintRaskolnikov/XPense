"use client";

import { useActionState } from "react";
import { LogIn } from "lucide-react";
import { loginAction, type AuthActionState } from "@/lib/django/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { translate, type TranslationMap } from "@/lib/i18n";

const initialState: AuthActionState = { status: "idle" };

type LoginFormProps = {
  translations?: TranslationMap;
};

export function LoginForm({ translations }: LoginFormProps) {
  const [state, formAction, pending] = useActionState(loginAction, initialState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <form action={formAction} className="space-y-4">
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="username">
          {t("username", "Username")}
        </label>
        <Input id="username" name="username" autoComplete="username" required />
      </div>
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-700" htmlFor="password">
          {t("password", "Password")}
        </label>
        <Input id="password" name="password" type="password" autoComplete="current-password" required />
      </div>
      {state.status === "error" ? (
        <p className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </p>
      ) : null}
      <Button className="w-full" disabled={pending} type="submit">
        <LogIn className="h-4 w-4" />
        {pending ? t("signing_in", "Signing in") : t("sign_in", "Sign in")}
      </Button>
    </form>
  );
}
