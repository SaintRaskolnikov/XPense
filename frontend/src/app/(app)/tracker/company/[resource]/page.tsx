import Link from "next/link";
import { redirect } from "next/navigation";
import { Clock, PlusCircle, QrCode, Search, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { bulkCompanyResourceAction } from "@/app/(app)/tracker/company/company-actions";
import { getBootstrap, getCompanyResourceList } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { shortDate } from "@/lib/xpense-format";
import { CompanyResourceListClient } from "./company-resource-list-client";
import { CancelInvitation } from "./cancel-invitation";

type CompanyResourceListPageProps = {
  params: Promise<{ resource: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

function appendSearchParams(params: URLSearchParams, query: Record<string, string | string[] | undefined>) {
  for (const [key, value] of Object.entries(query)) {
    if (Array.isArray(value)) {
      value.forEach((item) => {
        if (item) {
          params.append(key, item);
        }
      });
    } else if (value) {
      params.set(key, value);
    }
  }
}

export default async function CompanyResourceListPage({ params, searchParams }: CompanyResourceListPageProps) {
  const [{ resource }, query] = await Promise.all([params, searchParams]);
  const [payload, bootstrap] = await Promise.all([getCompanyResourceList(resource, query), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const canEdit = resource === "records" ? payload.profile.access.canManageRecords
    : resource === "documents" ? payload.profile.access.canManageDocuments : true;
  const resourceTranslationKey = resource.replaceAll("-", "_");
  const bulkAction = bulkCompanyResourceAction.bind(null, resource);
  const pageHref = (page: number) => {
    const nextQuery = new URLSearchParams();
    appendSearchParams(nextQuery, query);
    nextQuery.set("page", String(page));
    return `/tracker/company/${resource}/${nextQuery.size ? `?${nextQuery.toString()}` : ""}`;
  };

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company", "Company")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{payload.resource.title}</h1>
          <p className="mt-2 text-sm text-slate-600">{payload.profile.displayName}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {resource === "records" && canEdit && payload.profile.access.canManageDocuments ? (
            <Button asChild variant="secondary">
              <Link href="/tracker/company/records/scan/">
                <QrCode className="h-4 w-4" />
                {translate(translations, "company_scan_invoice", "Scan invoice")}
              </Link>
            </Button>
          ) : null}
          {resource === "documents" && canEdit && payload.profile.access.canManageRecords ? (
            <Button asChild variant="secondary">
              <Link href="/tracker/company/records/scan/">
                <QrCode className="h-4 w-4" />
                {translate(translations, "company_scan_qr", "Scan QR")}
              </Link>
            </Button>
          ) : null}
          {canEdit ? <Button asChild>
            <Link href={`/tracker/company/${resource}/add/`}>
              {resource === "documents" ? <Upload className="h-4 w-4" /> : <PlusCircle className="h-4 w-4" />}
              {formatTranslation(translations, "company_add_resource", "Add {resource}", { resource: payload.resource.singular })}
            </Link>
          </Button> : null}
        </div>
      </section>

      {query.deactivated === "1" ? (
        <p role="status" className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {translate(translations, "company_item_deactivated", "This item was deactivated because it has linked history. Its history was preserved.")}
        </p>
      ) : null}

      <Card>
        <CardContent className="p-4">
          <form action={`/tracker/company/${resource}/`} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="min-w-0 space-y-1.5 sm:col-span-2">
              <span className="text-sm font-medium text-slate-700">
                {translate(translations, `company_${resourceTranslationKey}_search`, translate(translations, "search", "Search"))}
              </span>
              <Input
                name="q"
                defaultValue={payload.query || ""}
                placeholder={translate(
                  translations,
                  `company_${resourceTranslationKey}_search_placeholder`,
                  formatTranslation(translations, "company_search_resource", "Search {resource}", {
                    resource: payload.resource.title.toLowerCase(),
                  }),
                )}
              />
            </label>
            {payload.filters.map((filter) => (
              <label key={filter.name} className="min-w-0 space-y-1.5">
                <span className="text-sm font-medium text-slate-700">{filter.label}</span>
                {filter.type === "date" ? (
                  <Input name={filter.name} type="date" defaultValue={filter.selected} />
                ) : (
                  <select
                    name={filter.name}
                    defaultValue={filter.selected}
                    className="h-10 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
                  >
                    <option value="">{filter.emptyLabel}</option>
                    {filter.options.map((option) => (
                      <option key={`${filter.name}-${option.code}`} value={option.code}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                )}
              </label>
            ))}
            <div className="flex flex-wrap items-end gap-2 sm:col-span-2 lg:col-span-4">
              <Button>
                <Search className="h-4 w-4" />
                {translate(translations, "company_apply_filters", "Apply filters")}
              </Button>
              <Button asChild variant="secondary">
                <Link href={`/tracker/company/${resource}/`}>
                  {translate(translations, "company_clear_filters", "Clear")}
                </Link>
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <CompanyResourceListClient
        resource={resource}
        payload={payload}
        translations={translations}
        action={bulkAction}
      />

      {payload.pagination.numPages > 1 ? (
        <nav className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm text-slate-600">
          <span>
            {payload.pagination.page} / {payload.pagination.numPages}
          </span>
          <div className="flex gap-2">
            {payload.pagination.hasPrevious ? (
              <Button asChild variant="secondary" size="sm">
                <Link href={pageHref(1)}>
                  {translate(translations, "First", "First")}
                </Link>
              </Button>
            ) : (
              <Button variant="secondary" size="sm" disabled>
                {translate(translations, "First", "First")}
              </Button>
            )}
            {payload.pagination.previousPage ? (
              <Button asChild variant="secondary" size="sm">
                <Link href={pageHref(payload.pagination.previousPage)}>
                  {translate(translations, "Prev", "Prev")}
                </Link>
              </Button>
            ) : null}
            {payload.pagination.nextPage ? (
              <Button asChild variant="secondary" size="sm">
                <Link href={pageHref(payload.pagination.nextPage)}>
                  {translate(translations, "Next", "Next")}
                </Link>
              </Button>
            ) : null}
            {payload.pagination.hasNext ? (
              <Button asChild variant="secondary" size="sm">
                <Link href={pageHref(payload.pagination.numPages)}>
                  {translate(translations, "Last", "Last")}
                </Link>
              </Button>
            ) : (
              <Button variant="secondary" size="sm" disabled>
                {translate(translations, "Last", "Last")}
              </Button>
            )}
          </div>
        </nav>
      ) : null}

      {resource === "members" && payload.pendingInvitations?.length ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_pending_invitations", "Pending invitations")}
            </h2>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_pending_invitations_help", "These users must accept from their own profile before they can access company data.")}
            </p>
          </CardHeader>
          <CardContent className="divide-y divide-slate-100 p-0">
            {payload.pendingInvitations.map((invitation) => (
              <article key={invitation.id} className="grid gap-3 px-5 py-4 sm:grid-cols-[auto_1fr_auto] sm:items-center">
                <span className="flex h-9 w-9 items-center justify-center rounded-md bg-amber-50 text-amber-700">
                  <Clock className="h-4 w-4" />
                </span>
                <div className="min-w-0">
                  <h3 className="truncate text-sm font-semibold text-slate-950">{invitation.invitedUsername}</h3>
                  <p className="mt-1 truncate text-xs text-slate-500">
                    {formatTranslation(translations, "company_invitation_invited_by", "{role} invited by {user}", {
                      role: invitation.accessRoleLabel,
                      user: invitation.invitedByUsername || "XPense",
                    })} · {shortDate(invitation.createdAt)}
                  </p>
                </div>
                <CancelInvitation id={invitation.id} label={translate(translations, "company_cancel_invitation", "Cancel invitation")} />
              </article>
            ))}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
