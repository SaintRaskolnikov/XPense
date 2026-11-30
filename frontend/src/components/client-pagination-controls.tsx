"use client";

import { Button } from "@/components/ui/button";
import { translate, type TranslationMap } from "@/lib/i18n";

export function ClientPaginationControls({ page, pageSize, total, onPageChange, onPageSizeChange, translations }: {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (size: number) => void;
  translations?: TranslationMap;
}) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const currentPage = Math.min(page, pages);
  return <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 py-3 text-sm">
    <span className="text-slate-600">{t("pagination_page", "Page")} {currentPage} / {pages} · {total} {t("pagination_items", "items")}</span>
    <div className="flex items-center gap-2">
      <label className="flex items-center gap-2 text-slate-600">{t("pagination_items_per_page", "Items per page")}
        <select value={pageSize} onChange={(event) => onPageSizeChange(Number(event.target.value))} className="h-9 rounded-md border border-slate-200 bg-white px-2 text-slate-950">
          {[5, 10, 20, 50, 100].map((size) => <option key={size} value={size}>{size}</option>)}
        </select>
      </label>
      <Button type="button" size="sm" variant="secondary" disabled={currentPage <= 1} onClick={() => onPageChange(currentPage - 1)}>{t("previous", "Previous")}</Button>
      <Button type="button" size="sm" variant="secondary" disabled={currentPage >= pages} onClick={() => onPageChange(currentPage + 1)}>{t("next", "Next")}</Button>
    </div>
  </div>;
}
