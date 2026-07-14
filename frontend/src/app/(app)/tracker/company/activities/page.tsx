import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, CheckCircle2, Clock3, FileCheck2, Scale, Upload, WalletCards } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyActivities } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { shortDate } from "@/lib/xpense-format";
import { updateCompanyActivityAction } from "@/app/(app)/tracker/company/company-actions";
import type { CompanyActivity } from "@/types/xpense";

type CompanyActivitiesPageProps = {
  searchParams: Promise<{ status?: string }>;
};

function ActivityIcon({ activity }: { activity: CompanyActivity }) {
  const className = "h-4 w-4";
  if (activity.activityType === "pay") {
    return <WalletCards className={className} />;
  }
  if (activity.activityType === "upload_document") {
    return <Upload className={className} />;
  }
  if (activity.activityType === "review") {
    return <FileCheck2 className={className} />;
  }
  if (activity.activityType === "reconcile") {
    return <Scale className={className} />;
  }
  return <CheckCircle2 className={className} />;
}

export default async function CompanyActivitiesPage({ searchParams }: CompanyActivitiesPageProps) {
  const filters = await searchParams;
  const [payload, bootstrap] = await Promise.all([
    getCompanyActivities({ status: filters.status }),
    getBootstrap(),
  ]);
  if (!payload || !bootstrap) {
    redirect("/");
  }

  const translations = bootstrap.translations;
  const selectedStatus = payload.selectedStatus || "open";
  const nextPath = `/tracker/company/activities/${selectedStatus ? `?status=${encodeURIComponent(selectedStatus)}` : ""}`;

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_follow_up", "Follow-up")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_activities_title", "Activities")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {translate(translations, "company_activities_desc", "Operational follow-ups are generated from company records, documents, and tax obligations.")}
          </p>
        </div>
        <Button asChild variant="secondary">
          <Link href="/tracker/company/">
            <ArrowLeft className="h-4 w-4" />
            {translate(translations, "company_panel", "Company panel")}
          </Link>
        </Button>
      </section>

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          [translate(translations, "company_open", "Open"), payload.counts.open],
          [translate(translations, "company_late_lower", "late"), payload.counts.late],
          [translate(translations, "company_done", "Done"), payload.counts.done],
          [translate(translations, "company_cancelled", "Cancelled"), payload.counts.cancelled],
        ].map(([label, value]) => (
          <Card key={String(label)}>
            <CardContent className="p-4">
              <p className="text-sm text-slate-500">{label}</p>
              <strong className="mt-1 block text-2xl font-semibold text-slate-950">{value}</strong>
            </CardContent>
          </Card>
        ))}
      </section>

      <Card>
        <CardContent className="p-4">
          <form action="/tracker/company/activities/" className="grid gap-3 sm:grid-cols-[minmax(0,280px)_auto] sm:items-end">
            <label className="min-w-0 space-y-1.5">
              <span className="text-sm font-medium text-slate-700">
                {translate(translations, "company_field_status", "Status")}
              </span>
              <select
                name="status"
                defaultValue={selectedStatus}
                className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
              >
                {payload.statusChoices.map((choice) => (
                  <option key={choice.code} value={choice.code}>
                    {choice.label}
                  </option>
                ))}
              </select>
            </label>
            <Button>
              <FileCheck2 className="h-4 w-4" />
              {translate(translations, "company_apply_filters", "Apply filters")}
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {translate(translations, "company_activities_title", "Activities")}
          </h2>
        </CardHeader>
        <CardContent className="p-0">
          {payload.activities.length ? (
            <div className="divide-y divide-slate-100">
              {payload.activities.map((activity) => (
                <article key={activity.id} className="grid gap-3 px-5 py-4 md:grid-cols-[auto_1fr_auto] md:items-center">
                  <span className={`flex h-10 w-10 items-center justify-center rounded-md ${activity.isLate ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700"}`}>
                    <ActivityIcon activity={activity} />
                  </span>
                  <div className="min-w-0">
                    {activity.url ? (
                      <Link href={activity.url} className="block min-w-0 hover:text-emerald-700">
                        <strong className="block truncate text-sm text-slate-950">{activity.summary}</strong>
                      </Link>
                    ) : (
                      <strong className="block truncate text-sm text-slate-950">{activity.summary}</strong>
                    )}
                    <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
                      <span>{activity.activityTypeLabel}</span>
                      <span>{shortDate(activity.dueDate)}</span>
                      {activity.assignedTo ? <span>{activity.assignedTo}</span> : null}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 md:justify-end">
                    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-1 text-xs font-semibold ${activity.isLate ? "bg-rose-100 text-rose-800" : "bg-slate-100 text-slate-700"}`}>
                      <Clock3 className="h-3.5 w-3.5" />
                      {activity.statusLabel}
                    </span>
                    {activity.status === "open" ? (
                      <form action={updateCompanyActivityAction} className="flex flex-wrap gap-2">
                        <input type="hidden" name="activity_id" value={activity.id} />
                        <input type="hidden" name="next" value={nextPath} />
                        <Button type="submit" name="action" value="done" variant="secondary" size="sm" title={translate(translations, "tooltip_company_activity_done", "Mark this follow-up as done.")}>
                          <CheckCircle2 className="h-4 w-4" />
                          {translate(translations, "company_done", "Done")}
                        </Button>
                        <Button type="submit" name="action" value="snooze" variant="secondary" size="sm" title={translate(translations, "tooltip_company_activity_snooze", "Move this follow-up forward by seven days.")}>
                          <Clock3 className="h-4 w-4" />
                          {translate(translations, "company_snooze", "Snooze")}
                        </Button>
                      </form>
                    ) : null}
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <p className="px-5 py-10 text-sm text-slate-500">{payload.emptyMessage}</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
