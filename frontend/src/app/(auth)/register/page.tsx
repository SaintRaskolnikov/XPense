import Link from "next/link";
import { redirect } from "next/navigation";
import { RegisterForm } from "@/app/(auth)/register/register-form";
import { getBootstrap } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { getPublicI18n } from "@/lib/public-i18n-server";

export default async function RegisterPage() {
  const [bootstrap, publicI18n] = await Promise.all([getBootstrap(), getPublicI18n()]);
  if (bootstrap) {
    redirect("/tracker/dashboard/");
  }
  const { language, translations } = publicI18n;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-6 py-10">
      <section className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
        <div className="mb-6">
          <Link href="/" className="mb-5 inline-flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-md bg-emerald-600 text-sm font-bold text-white">
              XP
            </span>
            <span className="text-sm font-semibold text-slate-950">XPense</span>
          </Link>
          <h1 className="text-2xl font-semibold text-slate-950">{t("create_your_account", "Create your account")}</h1>
          <p className="mt-1 text-sm text-slate-600">{t("register_intro", "Start with the new interface, backed by Django.")}</p>
        </div>
        <RegisterForm defaultLanguage={language} translations={translations} />
        <p className="mt-6 text-sm text-slate-600">
          {t("already_have_account", "Already have an account?")}{" "}
          <Link href="/" className="font-medium text-emerald-700 hover:text-emerald-800">
            {t("sign_in", "Sign in")}
          </Link>
        </p>
      </section>
    </main>
  );
}
