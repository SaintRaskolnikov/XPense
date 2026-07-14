import Link from "next/link";
import { Button } from "@/components/ui/button";
import { translate } from "@/lib/i18n";
import { getPublicI18n } from "@/lib/public-i18n-server";

export default async function NotFound() {
  const { translations } = await getPublicI18n();
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-6">
      <section className="max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-950">{t("page_not_found", "Page not found")}</h1>
        <p className="mt-2 text-sm text-slate-600">{t("route_not_available", "This route is not available in the new interface.")}</p>
        <Button asChild className="mt-5">
          <Link href="/tracker/dashboard/">{t("go_to_dashboard", "Go to dashboard")}</Link>
        </Button>
      </section>
    </main>
  );
}
