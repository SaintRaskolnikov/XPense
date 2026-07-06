import Image from "next/image";
import Link from "next/link";
import { Bell, LogOut, Menu, UserCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { personalNavItems } from "@/components/app-shell/nav-data";
import { logoutAction } from "@/app/(app)/account-actions";
import type { BootstrapPayload } from "@/types/xpense";

type AppShellProps = {
  bootstrap: BootstrapPayload;
  children: React.ReactNode;
};

export function AppShell({ bootstrap, children }: AppShellProps) {
  const unread = bootstrap.notifications.teamNotificationsUnreadCount;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-950">
      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-3 px-4 sm:px-6 lg:px-8">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation">
            <Menu className="h-5 w-5" />
          </Button>
          <Link href="/tracker/dashboard/" className="flex min-w-0 items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-md bg-emerald-600 text-sm font-bold text-white">
              XP
            </span>
            <span className="hidden leading-tight sm:block">
              <strong className="block text-sm">XPense</strong>
              <span className="block text-xs text-slate-500">Personal finance</span>
            </span>
          </Link>
          <nav className="ml-3 hidden items-center gap-1 lg:flex" aria-label="Primary">
            {personalNavItems.slice(0, 6).map((item) => {
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className="inline-flex h-10 items-center gap-2 rounded-md px-3 text-sm font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                  {item.label === "Notifications" && unread > 0 ? (
                    <span className="rounded-full bg-amber-500 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                      {unread}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <Link
              href="/tracker/notifications/"
              className="relative inline-flex h-10 w-10 items-center justify-center rounded-md text-slate-600 hover:bg-slate-100"
              aria-label="Notifications"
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
            </div>
            <form action={logoutAction}>
              <button
                className="inline-flex h-10 w-10 items-center justify-center rounded-md text-slate-600 hover:bg-slate-100"
                aria-label="Sign out"
                type="submit"
              >
                <LogOut className="h-5 w-5" />
              </button>
            </form>
          </div>
        </div>
      </header>

      <div className="mx-auto grid max-w-7xl grid-cols-1 gap-0 px-4 pb-24 sm:px-6 lg:grid-cols-[220px_1fr] lg:px-8">
        <aside className="sticky top-16 hidden h-[calc(100vh-4rem)] border-r border-slate-200 py-6 pr-4 lg:block">
          <nav className="space-y-1" aria-label="Sidebar">
            {personalNavItems.map((item) => {
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className="flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-slate-600 hover:bg-white hover:text-slate-950 hover:shadow-sm"
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </aside>
        <main className="min-w-0 py-6 lg:pl-8">{children}</main>
      </div>

      <nav
        className="fixed inset-x-0 bottom-0 z-50 grid grid-cols-5 border-t border-slate-200 bg-white px-2 py-2 lg:hidden"
        aria-label="Mobile"
      >
        {personalNavItems.slice(0, 5).map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className="flex flex-col items-center gap-1 rounded-md px-1 py-1.5 text-[11px] font-medium text-slate-600 hover:bg-slate-100"
            >
              <Icon className="h-5 w-5" />
              <span className="max-w-full truncate">{item.label}</span>
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
