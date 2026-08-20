import Link from "next/link";
import { redirect } from "next/navigation";
import { Bell, Building2, Check, CircleDollarSign, FolderKanban, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getNotifications } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { respondCompanyInvitationAction } from "@/app/(app)/account-actions";
import { markAllNotificationsReadAction, markNotificationReadAction } from "@/app/(app)/tracker/notification-actions";
import { confirmSettlementAction } from "@/app/(app)/team/team-actions";
import { respondProjectInvitationAction } from "@/app/(app)/tracker/project-actions";

type NotificationsPageProps = {
  searchParams: Promise<{ filter?: string; page?: string }>;
};

const filters = [
  { value: "all", label: "All" },
  { value: "unread", label: "Unread" },
  { value: "expenses", label: "Expenses" },
  { value: "settlements", label: "Settlements" },
  { value: "invitations", label: "Requests" },
];

export default async function NotificationsPage({ searchParams }: NotificationsPageProps) {
  const params = await searchParams;
  const [payload, bootstrap] = await Promise.all([getNotifications(params.filter, params.page), getBootstrap()]);
  if (!payload) {
    redirect("/");
  }
  const markAllAction = markAllNotificationsReadAction.bind(null, payload.activeFilter);
  const translations = bootstrap?.translations;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{translate(translations, "notifications", "Notifications")}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "activity_center", "Activity center")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {payload.unreadTotalCount} {translate(translations, "unread", "unread")} · {(payload.pendingCompanyInvitationsCount || 0) + (payload.pendingProjectInvitationsCount || 0)} {translate(translations, "access_requests", "access requests")}
          </p>
        </div>
        <form action={markAllAction}>
          <Button variant="secondary" title={translate(translations, "tooltip_notifications_mark_all", "Marks team expense alerts as read. Requests still need accept or deny.")}>
            <Check className="h-4 w-4" />
            {translate(translations, "mark_all_expense_alerts_read", "Mark all read")}
          </Button>
        </form>
      </section>

      <div className="flex flex-wrap gap-2">
        {filters.map((filter) => (
          <Button key={filter.value} asChild variant={payload.activeFilter === filter.value ? "default" : "secondary"} size="sm">
            <Link href={`/tracker/notifications/?filter=${filter.value}`}>
              {translate(translations, `notifications_filter_${filter.value}`, filter.label)}
            </Link>
          </Button>
        ))}
      </div>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{translate(translations, "feed", "Feed")}</h2>
        </CardHeader>
        <CardContent className="divide-y divide-slate-100 p-0">
          {payload.items.length ? (
            payload.items.map((item) => {
              const isExpense = item.kind === "expense";
              const isSettlement = item.kind === "settlement";
              const isCompanyInvitation = item.kind === "company-invitation";
              const isProjectInvitation = item.kind === "project-invitation";
              const isInvitation = isCompanyInvitation || isProjectInvitation;
              const markReadAction = isExpense ? markNotificationReadAction.bind(null, item.id, payload.activeFilter) : undefined;
              const confirmAction = isSettlement && item.canConfirm ? confirmSettlementAction.bind(null, item.teamCode, item.id) : undefined;
              const acceptAction = isCompanyInvitation && item.canRespond
                ? respondCompanyInvitationAction.bind(null, item.id, "accept")
                : isProjectInvitation && item.canRespond
                  ? respondProjectInvitationAction.bind(null, item.id, "accept")
                  : undefined;
              const declineAction = isCompanyInvitation && item.canRespond
                ? respondCompanyInvitationAction.bind(null, item.id, "decline")
                : isProjectInvitation && item.canRespond
                  ? respondProjectInvitationAction.bind(null, item.id, "decline")
                  : undefined;
              return (
                <article key={`${item.kind}-${item.id}`} className="grid gap-3 px-5 py-4 sm:grid-cols-[auto_1fr_auto] sm:items-center">
                  <span className={`flex h-10 w-10 items-center justify-center rounded-md ${item.isUnread ? "bg-amber-50 text-amber-700" : "bg-slate-100 text-slate-500"}`}>
                    {isExpense ? <Bell className="h-4 w-4" /> : isSettlement ? <CircleDollarSign className="h-4 w-4" /> : isProjectInvitation ? <FolderKanban className="h-4 w-4" /> : <Building2 className="h-4 w-4" />}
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
                    ) : isSettlement ? (
                      <>
                        <h3 className="truncate text-sm font-semibold text-slate-950">
                          {item.fromUsername} paid {item.toUsername}
                        </h3>
                        <p className="mt-1 text-xs text-slate-500">
                          {item.teamName} · {money(item.amount)} · {item.status} · {shortDate(item.createdAt)}
                        </p>
                      </>
                    ) : isCompanyInvitation ? (
                      <>
                        <h3 className="truncate text-sm font-semibold text-slate-950">
                          {translate(translations, "company_access_request", "Company access request")}: {item.profileName}
                        </h3>
                        <p className="mt-1 text-xs text-slate-500">
                          {translate(translations, "company_invited_by", "Invited by")} {item.invitedByUsername || "XPense"} · {item.accessRoleLabel} · {shortDate(item.createdAt)}
                        </p>
                      </>
                    ) : (
                      <>
                        <h3 className="truncate text-sm font-semibold text-slate-950">
                          {translate(translations, "project_access_request", "Project access request")}: {item.projectName}
                        </h3>
                        <p className="mt-1 text-xs text-slate-500">
                          {translate(translations, "project_invited_by", "Invited by")} {item.invitedByUsername || "XPense"} · {item.roleLabel} · {shortDate(item.createdAt)}
                        </p>
                      </>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button asChild variant="secondary" size="sm">
                      <Link href={item.deepLink}>{translate(translations, "open", "Open")}</Link>
                    </Button>
                    {isExpense && item.canMarkRead && markReadAction ? (
                      <form action={markReadAction}>
                        <Button variant="secondary" size="sm">{translate(translations, "mark_read", "Read")}</Button>
                      </form>
                    ) : null}
                    {isSettlement && confirmAction ? (
                      <form action={confirmAction}>
                        <Button size="sm">{translate(translations, "confirm_receipt_of", "Confirm")}</Button>
                      </form>
                    ) : null}
                    {isInvitation && acceptAction ? (
                      <form action={acceptAction}>
                        <Button size="sm">
                          <Check className="h-4 w-4" />
                          {translate(translations, "accept", "Accept")}
                        </Button>
                      </form>
                    ) : null}
                    {isInvitation && declineAction ? (
                      <form action={declineAction}>
                        <Button size="sm" variant="secondary">
                          <XCircle className="h-4 w-4" />
                          {translate(translations, "deny", "Deny")}
                        </Button>
                      </form>
                    ) : null}
                  </div>
                </article>
              );
            })
          ) : (
            <div className="flex flex-col items-center gap-3 py-12 text-center">
              <Bell className="h-8 w-8 text-slate-400" />
              <p className="text-sm text-slate-500">
                {translate(translations, "no_notifications_for_filter", "No notifications for this filter.")}
              </p>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
