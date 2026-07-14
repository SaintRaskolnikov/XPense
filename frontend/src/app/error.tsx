"use client";

import { Button } from "@/components/ui/button";
import { translate } from "@/lib/i18n";
import { publicTranslationsForLanguage } from "@/lib/public-i18n";

export default function Error({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const { translations } = publicTranslationsForLanguage(
    typeof navigator === "undefined" ? undefined : navigator.language,
  );
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-6">
      <section className="max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-950">{t("something_went_wrong", "Something went wrong")}</h1>
        <p className="mt-2 text-sm text-slate-600">{t("page_could_not_load", "The page could not be loaded.")}</p>
        <Button className="mt-5" onClick={reset}>
          {t("try_again", "Try again")}
        </Button>
      </section>
    </main>
  );
}
