"use client";

import { useState } from "react";
import { ClientPaginationControls } from "@/components/client-pagination-controls";
import { translate, type TranslationMap } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";

export function ContributionHistory({ contributions, language, translations }: {
  contributions: Array<{ id: number; amount: string; date: string }>;
  language: string;
  translations: TranslationMap;
}) {
  const [pageSize, setPageSize] = useState(5);
  const [page, setPage] = useState(1);
  const pageCount = Math.max(1, Math.ceil(contributions.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const visible = contributions.slice((currentPage - 1) * pageSize, currentPage * pageSize);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  return <>
    {contributions.length ? <ul className="mt-1 space-y-1 text-xs text-slate-600">
      {visible.map((contribution) => <li key={contribution.id}>{shortDate(contribution.date, language)} · {money(contribution.amount, language)}</li>)}
    </ul> : <p className="mt-1 text-xs text-slate-500">{t("investments_no_contributions", "No reinforcements recorded.")}</p>}
    {contributions.length ? <ClientPaginationControls page={currentPage} pageSize={pageSize} total={contributions.length} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1); }} translations={translations} /> : null}
  </>;
}
