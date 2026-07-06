import Link from "next/link";
import { redirect } from "next/navigation";
import { Bell, Check, CircleDollarSign } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getNotifications } from "@/lib/django/bootstrap";
import { money, shortDate } from "@/lib/xpense-format";
import { markAllNotificationsReadAction, markNotificationReadAction } from "@/app/(app)/tracker/notification-actions";
import { confirmSettlementAction } from "@/app/(app)/team/team-actions";

type NotificationsPageProps = {
  searchParams: Promise<{ filter?: string; page?: string }>;
};

const filters = [
  { value: "all", label: "All" },
  { value: "unread", label: "Unread" },
  { value: "expenses", label: "Expenses" },
  { value: "settlements", label: "Settlements" },
];

export default async function NotificationsPage({ searchParams }: NotificationsPageProps) {
  const params = await searchParams;
  const payload = await getNotifications(params.filter, params.page);
  if (!payload) {
    redirect("/");
  }
  const markAllAction = markAllNotificationsReadAction.bind(null, payload.activeFilter);

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">Notifications</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Activity center</h1>
          <p className="mt-2 text-sm text-slate-600">
            {payload.unreadTotalCount} unread across expenses and settlement confirmations.
          </p>
        </div>
        <form action={markAllAction}>
          <Button variant="secondary">
            <Check className="h-4 w-4" />
            Mark all read
          </Button>
        </form>
      </section>

      <div className="flex flex-wrap gap-2">
        {filters.map((filter) => (
          <Button key={filter.value} asChild variant={payload.activeFilter === filter.value ? "default" : "secondary"} size="sm">
            <Link href={`/tracker/notifications/?filter=${filter.value}`}>{filter.label}</Link>
          </Button>
        ))}
      </div>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Feed</h2>
        </CardHeader>
        <CardContent className="divide-y divide-slate-100 p-0">
          {payload.items.length ? (
            payload.items.map((item) => {
              const isExpense = item.kind === "expense";
              const markReadAction = isExpense ? markNotificationReadAction.bind(null, item.id, payload.activeFilter) : undefined;
              const confirmAction = !isExpense && item.canConfirm ? confirmSettlementAction.bind(null, item.teamCode, item.id) : undefined;
              return (
                <article key={`${item.kind}-${item.id}`} className="grid gap-3 px-5 py-4 sm:grid-cols-[auto_1fr_auto] sm:items-center">
                  <span className={`flex h-10 w-10 items-center justify-center rounded-md ${item.isUnread ? "bg-amber-50 text-amber-700" : "bg-slate-100 text-slate-500"}`}>
                    {isExpense ? <Bell className="h-4 w-4" /> : <CircleDollarSign className="h-4 w-4" />}
                  </span>
                  <div className="min-w-0">
                    {isExpense ? (
                      <>
                        <h3 className="truncate text-sm font-semibold text-slate-950">
                          {item.actorUsername} added {item.transactionDescription}
                        </h3>
                        <p className="mt-1 text-xs text-slate-500">
                          {item.teamName} · {money(item.amount)} · {shortDate(item.createdAt)}
                        </p>
                      </>
                    ) : (
                      <>
                        <h3 className="truncate text-sm font-semibold text-slate-950">
                          {item.fromUsername} paid {item.toUsername}
                        </h3>
                        <p className="mt-1 text-xs text-slate-500">
                          {item.teamName} · {money(item.amount)} · {item.status} · {shortDate(item.createdAt)}
                        </p>
                      </>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button asChild variant="secondary" size="sm">
                      <Link href={item.deepLink}>Open</Link>
                    </Button>
                    {isExpense && item.canMarkRead && markReadAction ? (
                      <form action={markReadAction}>
                        <Button variant="secondary" size="sm">Read</Button>
                      </form>
                    ) : null}
                    {!isExpense && confirmAction ? (
                      <form action={confirmAction}>
                        <Button size="sm">Confirm</Button>
                      </form>
                    ) : null}
                  </div>
                </article>
              );
            })
          ) : (
            <div className="flex flex-col items-center gap-3 py-12 text-center">
              <Bell className="h-8 w-8 text-slate-400" />
              <p className="text-sm text-slate-500">No notifications for this filter.</p>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
