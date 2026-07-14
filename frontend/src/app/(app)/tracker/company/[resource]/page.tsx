import Link from "next/link";
import { redirect } from "next/navigation";
import { Clock, PlusCircle, QrCode, Search, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { getCompanyResourceList } from "@/lib/django/bootstrap";
import { money, shortDate } from "@/lib/xpense-format";

type CompanyResourceListPageProps = {
  params: Promise<{ resource: string }>;
  searchParams: Promise<{ q?: string }>;
};

export default async function CompanyResourceListPage({ params, searchParams }: CompanyResourceListPageProps) {
  const [{ resource }, query] = await Promise.all([params, searchParams]);
  const payload = await getCompanyResourceList(resource, query.q);
  if (!payload) {
    redirect("/");
  }

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">Company</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{payload.resource.title}</h1>
          <p className="mt-2 text-sm text-slate-600">{payload.profile.displayName}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {resource === "records" ? (
            <Button asChild variant="secondary">
              <Link href="/tracker/company/records/scan/">
                <QrCode className="h-4 w-4" />
                Scan invoice
              </Link>
            </Button>
          ) : null}
          {resource === "documents" ? (
            <Button asChild variant="secondary">
              <Link href="/tracker/company/records/scan/">
                <QrCode className="h-4 w-4" />
                Scan QR
              </Link>
            </Button>
          ) : null}
          <Button asChild>
            <Link href={`/tracker/company/${resource}/add/`}>
              {resource === "documents" ? <Upload className="h-4 w-4" /> : <PlusCircle className="h-4 w-4" />}
              Add {payload.resource.singular}
            </Link>
          </Button>
        </div>
      </section>

      <Card>
        <CardContent className="p-4">
          <form action={`/tracker/company/${resource}/`} className="grid gap-3 sm:grid-cols-[1fr_auto]">
            <Input name="q" defaultValue={query.q || ""} placeholder={`Search ${payload.resource.title.toLowerCase()}`} />
            <Button variant="secondary">
              <Search className="h-4 w-4" />
              Search
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Items</h2>
        </CardHeader>
        <CardContent className="divide-y divide-slate-100 p-0">
          {payload.items.length ? (
            payload.items.map((item) => (
              <Link
                key={item.id}
                href={`/tracker/company/${resource}/${item.id}/`}
                className="grid gap-2 px-5 py-4 hover:bg-slate-50 sm:grid-cols-[1fr_auto] sm:items-center"
              >
                <div className="min-w-0">
                  <h3 className="truncate text-sm font-semibold text-slate-950">{item.title}</h3>
                  <p className="mt-1 truncate text-xs text-slate-500">
                    {item.subtitle} {item.createdAt ? `· ${shortDate(item.createdAt)}` : ""}
                  </p>
                </div>
                {item.amount ? <strong className="text-sm text-slate-950">{money(item.amount)}</strong> : null}
              </Link>
            ))
          ) : (
            <p className="px-5 py-10 text-sm text-slate-500">No items found.</p>
          )}
        </CardContent>
      </Card>

      {resource === "members" && payload.pendingInvitations?.length ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">Pending invitations</h2>
            <p className="text-sm text-slate-500">
              These users must accept from their own profile before they can access company data.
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
                    {invitation.accessRoleLabel} · invited by {invitation.invitedByUsername || "XPense"} · {shortDate(invitation.createdAt)}
                  </p>
                </div>
                <span className="rounded-full bg-amber-100 px-2 py-1 text-xs font-semibold text-amber-800">
                  {invitation.status}
                </span>
              </article>
            ))}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
