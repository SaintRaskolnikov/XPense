"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import type { FormEvent, MouseEvent } from "react";
import { useEffect, useState } from "react";
import { Bell, ChevronDown, KeyRound, LogOut, Menu, UserCircle, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { AppSearch } from "@/components/app-shell/app-search";
import {
  accountNavItems,
  companyNavGroups,
  personalNavItems,
  type AppNavGroup,
  type AppNavItem,
} from "@/components/app-shell/nav-data";
import { logoutAction } from "@/app/(app)/account-actions";
import { CompanySelector } from "@/app/(app)/tracker/company/company-selector";
import { translate } from "@/lib/i18n";
import type { BootstrapPayload } from "@/types/xpense";

type AppShellBootstrap = Pick<BootstrapPayload, "user" | "notifications" | "companyAccess" | "companies" | "translations">;

type AppShellProps = {
  bootstrap: AppShellBootstrap;
  children: React.ReactNode;
};

const prefetchedShellHrefs = new Set<string>();

export function AppShell({ bootstrap, children }: AppShellProps) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [navigating, setNavigating] = useState(false);
  const [openCompanyGroups, setOpenCompanyGroups] = useState<string[]>(() =>
    companyNavGroups.filter((group) => group.defaultOpen).map((group) => group.id),
  );
  const unread = bootstrap.notifications.teamNotificationsUnreadCount;
  const isCompanyMode = pathname === "/tracker/company" || pathname.startsWith("/tracker/company/");
  const visibleCompanyGroups = companyNavGroups.map((group) => ({
    ...group,
    items: group.items.filter((item) => !item.href.startsWith("/tracker/company/services/") || bootstrap.companyAccess?.canManageRecords),
  }));
  const navItems = isCompanyMode ? visibleCompanyGroups.flatMap((group) => group.items) : personalNavItems;
  const searchableItems = [
    ...navItems.flatMap((item) => [item, ...(item.children || [])]),
    ...accountNavItems,
  ];
  const homeHref = isCompanyMode ? "/tracker/company/" : "/tracker/dashboard/";
  const workspaceLabel = isCompanyMode
    ? translate(bootstrap.translations, "company_workspace", "Company workspace")
    : translate(bootstrap.translations, "personal_finance", "Personal finance");
  const loadingLabel = translate(bootstrap.translations, "loading", "Loading...");
  const openNavigationLabel = translate(bootstrap.translations, "open_navigation", "Open navigation");
  const closeNavigationLabel = translate(bootstrap.translations, "close_navigation", "Close navigation");

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      setNavigating(false);
      setMobileOpen(false);
    }, 0);
    return () => window.clearTimeout(timeout);
  }, [pathname, searchParams]);

  useEffect(() => {
    if (!navigating) {
      return;
    }
    const timeout = window.setTimeout(() => setNavigating(false), 8000);
    return () => window.clearTimeout(timeout);
  }, [navigating]);

  useEffect(() => {
    const showBackForwardLoading = () => setNavigating(true);
    window.addEventListener("popstate", showBackForwardLoading);
    return () => window.removeEventListener("popstate", showBackForwardLoading);
  }, []);

  function prefetchInternalHref(href: string) {
    if (!href.startsWith("/") || href.startsWith("//") || href.includes("/export-")) {
      return;
    }
    if (prefetchedShellHrefs.has(href)) {
      return;
    }
    prefetchedShellHrefs.add(href);
    router.prefetch(href);
  }

  function navigationIntentProps(href: string) {
    return {
      // The shell contains many routes. Prefetch on intent instead of loading every route on first paint.
      prefetch: false as const,
      onPointerEnter: () => prefetchInternalHref(href),
      onFocus: () => prefetchInternalHref(href),
    };
  }

  function beginNavigationForClick(event: MouseEvent<HTMLElement>) {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
      return;
    }
    if (!(event.target instanceof Element)) {
      return;
    }
    const anchor = event.target.closest("a");
    if (!anchor) {
      return;
    }
    const href = anchor.getAttribute("href");
    const target = anchor.getAttribute("target");
    if (!href || href.startsWith("#") || target === "_blank" || anchor.hasAttribute("download")) {
      return;
    }
    const url = new URL(href, window.location.href);
    if (url.origin !== window.location.origin) {
      return;
    }
    if (`${url.pathname}${url.search}` !== `${window.location.pathname}${window.location.search}`) {
      setNavigating(true);
    }
  }

  function beginNavigationForSubmit(event: FormEvent<HTMLElement>) {
    if (event.defaultPrevented) {
      return;
    }
    setNavigating(true);
  }

  function labelFor(item: { label: string; labelKey?: string }) {
    return item.labelKey ? translate(bootstrap.translations, item.labelKey, item.label) : item.label;
  }

  function tooltipFor(item: { label: string; labelKey?: string; tooltipKey?: string }) {
    return item.tooltipKey ? translate(bootstrap.translations, item.tooltipKey, labelFor(item)) : labelFor(item);
  }

  function isActiveHref(href: string) {
    const normalize = (value: string) => value.replace(/\/+$/, "") || "/";
    const itemUrl = new URL(href, "http://xpense.local");
    const currentPath = normalize(pathname);
    const itemPath = normalize(itemUrl.pathname);
    const pathMatches = currentPath === itemPath || (itemPath !== "/tracker/company" && currentPath.startsWith(`${itemPath}/`));
    if (!pathMatches || !itemUrl.search) return pathMatches;
    return [...itemUrl.searchParams].every(([key, value]) => searchParams.get(key) === value);
  }

  function toggleCompanyGroup(groupId: string) {
    setOpenCompanyGroups((current) =>
      current.includes(groupId) ? current.filter((id) => id !== groupId) : [...current, groupId],
    );
  }

  function renderNavLink(item: AppNavItem, options: { mobile?: boolean; onClick?: () => void } = {}) {
    const Icon = item.icon;
    const itemLabel = labelFor(item);
    const active = isActiveHref(item.href);
    const baseClass = options.mobile
      ? "flex min-w-0 items-center gap-3 rounded-md px-3 py-2 text-sm font-medium"
      : "flex min-w-0 items-center gap-3 rounded-md px-3 py-2 text-sm font-medium";
    const stateClass = active
      ? "bg-white text-slate-950 shadow-sm ring-1 ring-slate-200"
      : "text-slate-600 hover:bg-white hover:text-slate-950 hover:shadow-sm";
    const childActive = item.children?.some((child) => isActiveHref(child.href));
    return (
      <div key={item.href} className="min-w-0">
      <Link
        href={item.href}
        title={tooltipFor(item)}
        aria-current={active ? "page" : undefined}
        {...navigationIntentProps(item.href)}
        onClick={options.onClick}
        className={`${baseClass} ${stateClass}`}
      >
        <Icon className="h-4 w-4 shrink-0" />
        <span className="min-w-0 truncate">{itemLabel}</span>
      </Link>
        {item.children && (active || childActive) ? (
          <div className="ml-5 mt-1 space-y-1 border-l border-slate-200 pl-2">
            {item.children.map((child) => {
              const ChildIcon = child.icon;
              const childIsActive = isActiveHref(child.href);
              return (
                <Link
                  key={child.href}
                  href={child.href}
                  title={tooltipFor(child)}
                  aria-current={childIsActive ? "page" : undefined}
                  {...navigationIntentProps(child.href)}
                  onClick={options.onClick}
                  className={`flex min-w-0 items-center gap-2 rounded-md px-2 py-1.5 text-xs font-medium ${
                    childIsActive ? "bg-emerald-50 text-emerald-900" : "text-slate-500 hover:bg-white hover:text-slate-900"
                  }`}
                >
                  <ChildIcon className="h-3.5 w-3.5 shrink-0" />
                  <span className="truncate">{labelFor(child)}</span>
                </Link>
              );
            })}
          </div>
        ) : null}
      </div>
    );
  }

  function renderCompanyGroups(groups: AppNavGroup[], options: { mobile?: boolean; onLinkClick?: () => void } = {}) {
    return groups.map((group) => {
      const hasActiveItem = group.items.some((item) => isActiveHref(item.href) || item.children?.some((child) => isActiveHref(child.href)));
      const isOpen = openCompanyGroups.includes(group.id) || hasActiveItem;
      const groupLabel = translate(bootstrap.translations, group.labelKey, group.label);
      return (
        <section key={group.id} className="min-w-0">
          <button
            type="button"
            className="flex w-full min-w-0 items-center justify-between gap-2 rounded-md px-3 py-2 text-xs font-semibold uppercase tracking-normal text-slate-500 hover:bg-slate-100 hover:text-slate-700"
            aria-expanded={isOpen}
            onClick={() => toggleCompanyGroup(group.id)}
          >
            <span className="min-w-0 truncate">{groupLabel}</span>
            <ChevronDown className={`h-4 w-4 shrink-0 transition-transform ${isOpen ? "rotate-180" : ""}`} />
          </button>
          {isOpen ? (
            <div className="mt-1 space-y-1 pb-2">
              {group.items.map((item) => renderNavLink(item, { mobile: options.mobile, onClick: options.onLinkClick }))}
            </div>
          ) : null}
        </section>
      );
    });
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-950" onClickCapture={beginNavigationForClick} onSubmitCapture={beginNavigationForSubmit}>
      {navigating ? (
        <div className="fixed inset-x-0 top-0 z-[70]" role="status" aria-live="polite" aria-label={loadingLabel}>
          <div className="h-1 overflow-hidden bg-emerald-100">
            <div className="h-full w-1/2 animate-pulse rounded-r-full bg-emerald-500" />
          </div>
          <div className="pointer-events-none mx-auto mt-3 w-fit rounded-md border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700 shadow-lg">
            {loadingLabel}
          </div>
        </div>
      ) : null}
      <header className="sticky top-0 z-40 min-w-0 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 min-w-0 max-w-[1440px] items-center gap-3 px-4 sm:px-6 lg:px-8">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="lg:hidden"
            aria-label={openNavigationLabel}
            onClick={() => setMobileOpen(true)}
          >
            <Menu className="h-5 w-5" />
          </Button>
          <Link href={homeHref} className="flex min-w-0 shrink-0 items-center gap-3" {...navigationIntentProps(homeHref)}>
            <span className="flex h-9 w-9 items-center justify-center rounded-md bg-emerald-600 text-sm font-bold text-white">
              XP
            </span>
            <span className="hidden min-w-0 max-w-32 leading-tight sm:block">
              <strong className="block text-sm">XPense</strong>
              <span className="block truncate text-xs text-slate-500">{workspaceLabel}</span>
            </span>
          </Link>
          <div className="hidden min-w-0 shrink-0 items-center xl:flex xl:w-52 2xl:w-60">
            <AppSearch items={searchableItems} translations={bootstrap.translations} />
          </div>
          <nav className="hidden min-w-0 flex-1 items-center justify-end gap-0.5 overflow-hidden lg:flex" aria-label={translate(bootstrap.translations, "primary_navigation", "Primary navigation")}>
            {navItems.slice(0, 6).map((item, index) => {
              const Icon = item.icon;
              const itemLabel = labelFor(item);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  title={tooltipFor(item)}
                  {...navigationIntentProps(item.href)}
                  className={`h-10 min-w-0 shrink items-center gap-1.5 rounded-md px-2 text-sm font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-950 ${index >= 4 ? "hidden 2xl:inline-flex" : "inline-flex"}`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="min-w-0 truncate">{itemLabel}</span>
                  {item.href === "/tracker/notifications/" && unread > 0 ? (
                    <span className="rounded-full bg-amber-500 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                      {unread}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex shrink-0 items-center gap-2">
            <Link
              href="/tracker/notifications/"
              {...navigationIntentProps("/tracker/notifications/")}
              className="relative inline-flex h-10 w-10 items-center justify-center rounded-md text-slate-600 hover:bg-slate-100"
              aria-label={translate(bootstrap.translations, "notifications", "Notifications")}
              title={translate(bootstrap.translations, "tooltip_personal_notifications", "Open notifications and requests.")}
            >
              <Bell className="h-5 w-5" />
              {unread > 0 ? (
                <span className="absolute right-1.5 top-1.5 h-2.5 w-2.5 rounded-full bg-amber-500" />
              ) : null}
            </Link>
            <div className="hidden items-center gap-2 rounded-md border border-slate-200 bg-white px-2 py-1 sm:flex">
              {bootstrap.user.profilePictureUrl ? (
                <Image
                  src={bootstrap.user.profilePictureUrl}
                  alt=""
                  width={32}
                  height={32}
                  className="h-8 w-8 rounded-full object-cover"
                />
              ) : (
                <UserCircle className="h-8 w-8 text-slate-400" />
              )}
              <span className="max-w-32 truncate text-sm font-medium">{bootstrap.user.username}</span>
              <Link
                href="/edit-profile/"
                {...navigationIntentProps("/edit-profile/")}
                className="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-950"
                aria-label={translate(bootstrap.translations, "edit_profile", "Edit profile")}
                title={translate(bootstrap.translations, "tooltip_account_profile", "Edit profile, language, and pending company requests.")}
              >
                <UserCircle className="h-4 w-4" />
              </Link>
              <Link
                href="/change-password/"
                {...navigationIntentProps("/change-password/")}
                className="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-950"
                aria-label={translate(bootstrap.translations, "change_password", "Change password")}
                title={translate(bootstrap.translations, "tooltip_account_password", "Update your account password.")}
              >
                <KeyRound className="h-4 w-4" />
              </Link>
            </div>
            <form action={logoutAction}>
              <button
                className="inline-flex h-10 w-10 items-center justify-center rounded-md text-slate-600 hover:bg-slate-100"
                aria-label={translate(bootstrap.translations, "sign_out", "Sign out")}
                title={translate(bootstrap.translations, "sign_out", "Sign out")}
                type="submit"
              >
                <LogOut className="h-5 w-5" />
              </button>
            </form>
          </div>
        </div>
      </header>

      {isCompanyMode && bootstrap.companyAccess ? (
        <div className="border-b border-emerald-200 bg-emerald-100 px-4 py-2 text-sm text-emerald-950 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-[1440px]">
            <CompanySelector
              companies={bootstrap.companies}
              selected={bootstrap.companyAccess.profileId}
              label={translate(bootstrap.translations, "company_select_workspace", "Select company")}
              activeLabel={translate(bootstrap.translations, "company_active_workspace", "Active company")}
              submitLabel={translate(bootstrap.translations, "company_go_to_workspace", "Go")}
            />
          </div>
        </div>
      ) : null}

      {mobileOpen ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            className="absolute inset-0 bg-slate-950/30"
            aria-label={closeNavigationLabel}
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-[min(86vw,320px)] overflow-y-auto border-r border-slate-200 bg-white p-4 shadow-xl">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <strong className="block text-sm text-slate-950">XPense</strong>
                <span className="text-xs text-slate-500">{workspaceLabel}</span>
              </div>
              <Button type="button" variant="ghost" size="icon" aria-label={closeNavigationLabel} onClick={() => setMobileOpen(false)}>
                <X className="h-5 w-5" />
              </Button>
            </div>
            <div className="mb-4">
              <AppSearch items={searchableItems} translations={bootstrap.translations} />
            </div>
            <nav className="space-y-2" aria-label={translate(bootstrap.translations, "mobile_workspace_navigation", "Mobile workspace navigation")}>
              {isCompanyMode
                ? renderCompanyGroups(visibleCompanyGroups, { mobile: true, onLinkClick: () => setMobileOpen(false) })
                : navItems.map((item) => renderNavLink(item, { mobile: true, onClick: () => setMobileOpen(false) }))}
            </nav>
            <div className="mt-5 border-t border-slate-100 pt-4">
              <p className="px-3 pb-2 text-xs font-semibold uppercase tracking-normal text-slate-400">
                {translate(bootstrap.translations, "account", "Account")}
              </p>
              {accountNavItems.map((item) => {
                const Icon = item.icon;
                const itemLabel = labelFor(item);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    title={tooltipFor(item)}
                    {...navigationIntentProps(item.href)}
                    onClick={() => setMobileOpen(false)}
                    className="flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Icon className="h-4 w-4" />
                    {itemLabel}
                  </Link>
                );
              })}
            </div>
          </aside>
        </div>
      ) : null}

      <div className="mx-auto grid max-w-7xl grid-cols-1 gap-0 px-4 pb-24 sm:px-6 lg:grid-cols-[250px_minmax(0,1fr)] lg:px-8">
        <aside className="sticky top-16 hidden h-[calc(100vh-4rem)] min-h-0 overflow-hidden border-r border-slate-200 py-4 pr-3 lg:block">
          <nav className="flex h-full min-h-0 flex-col" aria-label={translate(bootstrap.translations, "sidebar_navigation", "Sidebar navigation")}>
            <div className="min-h-0 flex-1 space-y-2 overflow-y-auto overscroll-contain pr-1">
              {isCompanyMode ? renderCompanyGroups(visibleCompanyGroups) : navItems.map((item) => renderNavLink(item))}
            </div>
            <div className="mt-4 shrink-0 border-t border-slate-200 pt-4">
              <p className="px-3 pb-2 text-xs font-semibold uppercase tracking-normal text-slate-400">
                {translate(bootstrap.translations, "account", "Account")}
              </p>
              {accountNavItems.map((item) => {
                const Icon = item.icon;
                const itemLabel = labelFor(item);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    title={tooltipFor(item)}
                    {...navigationIntentProps(item.href)}
                    className="flex min-w-0 items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-slate-600 hover:bg-white hover:text-slate-950 hover:shadow-sm"
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="min-w-0 truncate">{itemLabel}</span>
                  </Link>
                );
              })}
              <Link
                href="/delete-profile/"
                {...navigationIntentProps("/delete-profile/")}
                className="flex min-w-0 items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-rose-600 hover:bg-white hover:text-rose-700 hover:shadow-sm"
              >
                <UserCircle className="h-4 w-4 shrink-0" />
                <span className="min-w-0 truncate">{translate(bootstrap.translations, "delete_account", "Delete profile")}</span>
              </Link>
            </div>
          </nav>
        </aside>
        <main className="min-w-0 py-6 lg:pl-8">{children}</main>
      </div>

      <nav
        className="fixed inset-x-0 bottom-0 z-50 grid grid-cols-5 border-t border-slate-200 bg-white px-2 py-2 lg:hidden"
        aria-label={translate(bootstrap.translations, "mobile_navigation", "Mobile navigation")}
      >
        {navItems.slice(0, 5).map((item) => {
          const Icon = item.icon;
          const itemLabel = labelFor(item);
          return (
            <Link
              key={item.href}
              href={item.href}
              title={tooltipFor(item)}
              {...navigationIntentProps(item.href)}
              className="flex flex-col items-center gap-1 rounded-md px-1 py-1.5 text-[11px] font-medium text-slate-600 hover:bg-slate-100"
            >
              <Icon className="h-5 w-5" />
              <span className="max-w-full truncate">{itemLabel}</span>
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
