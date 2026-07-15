"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { AppNavItem } from "@/components/app-shell/nav-data";

type AppSearchProps = {
  items: AppNavItem[];
  translations?: TranslationMap;
};

export function AppSearch({ items, translations }: AppSearchProps) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const searchRef = useRef<HTMLDivElement>(null);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  const results = useMemo(() => {
    const normalizedQuery = query.trim().toLocaleLowerCase();
    if (!normalizedQuery) {
      return [];
    }
    const seen = new Set<string>();
    return items
      .filter((item) => {
        if (seen.has(item.href)) {
          return false;
        }
        seen.add(item.href);
        const label = item.labelKey ? translate(translations, item.labelKey, item.label) : item.label;
        const tooltip = item.tooltipKey ? translate(translations, item.tooltipKey, label) : label;
        return `${label} ${tooltip} ${item.href}`.toLocaleLowerCase().includes(normalizedQuery);
      })
      .slice(0, 8);
  }, [items, query, translations]);

  useEffect(() => {
    function closeOnOutsideClick(event: MouseEvent) {
      if (searchRef.current && !searchRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", closeOnOutsideClick);
    return () => document.removeEventListener("mousedown", closeOnOutsideClick);
  }, []);

  return (
    <div ref={searchRef} className="relative min-w-0 flex-1 md:max-w-xs lg:max-w-sm">
      <label className="relative block">
        <span className="sr-only">{t("search_functions", "Search functions")}</span>
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
        <input
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              setQuery("");
              setOpen(false);
            }
          }}
          placeholder={t("search_functions_placeholder", "Search functions...")}
          className="h-10 w-full rounded-md border border-slate-200 bg-slate-50 pl-9 pr-9 text-sm text-slate-950 outline-none transition placeholder:text-slate-400 focus:border-emerald-500 focus:bg-white focus:ring-2 focus:ring-emerald-100"
          type="search"
          autoComplete="off"
        />
        {query ? (
          <button
            type="button"
            className="absolute right-2 top-1/2 flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-md text-slate-400 hover:bg-slate-200 hover:text-slate-700"
            aria-label={t("clear_search", "Clear search")}
            onClick={() => {
              setQuery("");
              setOpen(true);
            }}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        ) : null}
      </label>
      {open && query.trim() ? (
        <div className="absolute inset-x-0 top-full z-50 mt-2 overflow-hidden rounded-md border border-slate-200 bg-white shadow-lg" role="listbox">
          {results.length ? (
            results.map((item) => {
              const label = item.labelKey ? t(item.labelKey, item.label) : item.label;
              const tooltip = item.tooltipKey ? t(item.tooltipKey, label) : label;
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  prefetch={false}
                  className="flex min-w-0 items-center gap-3 px-3 py-2.5 text-sm text-slate-700 hover:bg-emerald-50 hover:text-slate-950"
                  role="option"
                  onClick={() => {
                    setQuery("");
                    setOpen(false);
                  }}
                >
                  <Icon className="h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
                  <span className="min-w-0">
                    <strong className="block truncate font-medium">{label}</strong>
                    <span className="block truncate text-xs text-slate-500">{tooltip}</span>
                  </span>
                </Link>
              );
            })
          ) : (
            <p className="px-3 py-3 text-sm text-slate-500">{t("search_no_results", "No matching functions found.")}</p>
          )}
        </div>
      ) : null}
    </div>
  );
}
