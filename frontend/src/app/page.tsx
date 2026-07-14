import Link from "next/link";
import { redirect } from "next/navigation";
import { LoginForm } from "@/app/login-form";
import { getBootstrap } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { getPublicI18n } from "@/lib/public-i18n-server";

export default async function LoginPage() {
  const [bootstrap, publicI18n] = await Promise.all([getBootstrap(), getPublicI18n()]);
  if (bootstrap) {
    redirect("/tracker/dashboard/");
  }
  const { translations } = publicI18n;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const featureItems = [
    t("balance", "Balance"),
    t("teams", "Teams"),
    t("company", "Company"),
    t("goals", "Goals"),
    t("documents", "Documents"),
    t("reports", "Reports"),
  ];

  return (
    <main className="grid min-h-screen grid-cols-1 bg-slate-50 lg:grid-cols-[minmax(420px,520px)_1fr]">
      <section className="flex min-h-screen flex-col justify-center px-6 py-10 sm:px-10">
        <div className="mx-auto w-full max-w-sm">
          <div className="mb-8 flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-md bg-emerald-600 text-sm font-bold text-white">
              XP
            </span>
            <div>
              <h1 className="text-xl font-semibold text-slate-950">XPense</h1>
              <p className="text-sm text-slate-500">{t("finance_workspace", "Finance workspace")}</p>
            </div>
          </div>
          <LoginForm translations={translations} />
          <p className="mt-6 text-sm text-slate-600">
            {t("login_new_here", "New here?")}{" "}
            <Link href="/register/" className="font-medium text-emerald-700 hover:text-emerald-800">
              {t("create_account", "Create account")}
            </Link>
          </p>
        </div>
      </section>
      <section className="hidden min-h-screen border-l border-slate-200 bg-white p-10 lg:flex lg:flex-col lg:justify-between">
        <div className="grid grid-cols-3 gap-3">
          {featureItems.map((item) => (
            <div key={item} className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm font-medium">
              {item}
            </div>
          ))}
        </div>
        <div>
          <p className="max-w-2xl text-4xl font-semibold leading-tight text-slate-950">
            {t("login_side_intro", "A faster interface for the finance flows already running in Django.")}
          </p>
          <p className="mt-4 max-w-xl text-base text-slate-600">
            {t("login_side_detail", "The new UI is deployed separately and keeps the existing backend as the secure source of truth.")}
          </p>
        </div>
      </section>
    </main>
  );
}
