import Link from "next/link";
import { Button } from "@/components/ui/button";
import { translate, type TranslationMap } from "@/lib/i18n";

export type PaginationInfo = {
  page: number;
  pageSize: number;
  total: number;
  numPages: number;
  hasNext: boolean;
  hasPrevious: boolean;
};

type PaginationControlsProps = {
  pagination: PaginationInfo;
  basePath: string;
  query?: Record<string, string | string[] | undefined>;
  pageParam?: string;
  pageSizeParam?: string;
  translations?: TranslationMap;
};

const PAGE_SIZES = [5, 10, 20, 50, 100];

export function PaginationControls({
  pagination,
  basePath,
  query = {},
  pageParam = "page",
  pageSizeParam = "page_size",
  translations,
}: PaginationControlsProps) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const hrefFor = (page: number) => {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (key === pageParam || key === pageSizeParam) continue;
      if (Array.isArray(value)) value.forEach((item) => params.append(key, item));
      else if (value) params.set(key, value);
    }
    params.set(pageParam, String(page));
    params.set(pageSizeParam, String(pagination.pageSize));
    return `${basePath}?${params.toString()}`;
  };

  return (
    <nav aria-label={t("pagination", "Pagination")} className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-4 py-3 text-sm">
      <span className="text-slate-600">
        {t("pagination_page", "Page")} {pagination.page} / {pagination.numPages} · {pagination.total} {t("pagination_items", "items")}
      </span>
      <div className="flex flex-wrap items-center gap-2">
        <form action={basePath} method="get" className="flex items-center gap-2">
          {Object.entries(query).map(([key, value]) => key !== pageParam && key !== pageSizeParam
            ? (Array.isArray(value)
              ? value.map((item, index) => <input key={`${key}-${index}`} type="hidden" name={key} value={item} />)
              : value ? <input key={key} type="hidden" name={key} value={value} /> : null)
            : null)}
          <label className="flex items-center gap-2 text-slate-600">
            {t("pagination_items_per_page", "Items per page")}
            <select name={pageSizeParam} defaultValue={String(pagination.pageSize)} className="h-9 rounded-md border border-slate-200 bg-white px-2 text-slate-950">
              {PAGE_SIZES.map((size) => <option key={size} value={size}>{size}</option>)}
            </select>
          </label>
          <Button size="sm" variant="secondary">{t("apply", "Apply")}</Button>
        </form>
        {pagination.numPages > 1 ? <>
          {pagination.hasPrevious ? <Button asChild size="sm" variant="secondary"><Link href={hrefFor(pagination.page - 1)}>{t("previous", "Previous")}</Link></Button> : null}
          {pagination.hasNext ? <Button asChild size="sm" variant="secondary"><Link href={hrefFor(pagination.page + 1)}>{t("next", "Next")}</Link></Button> : null}
        </> : null}
      </div>
    </nav>
  );
}
