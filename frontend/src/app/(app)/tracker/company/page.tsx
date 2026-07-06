import Link from "next/link";
import { redirect } from "next/navigation";
import { Building2, PlusCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getCompanyOverview } from "@/lib/django/bootstrap";
import { money } from "@/lib/xpense-format";

export default async function CompanyPage() {
  const payload = await getCompanyOverview();
  if (!payload) {
    redirect("/");
  }

  if (payload.needsSetup || !payload.profile) {
    redirect("/tracker/company/setup/");
  }

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">Company</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{payload.profile.displayName}</h1>
          <p className="mt-2 text-sm text-slate-600">NIPC {payload.profile.nipc || "not set"}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild>
            <Link href="/tracker/company/records/add/">
              <PlusCircle className="h-4 w-4" />
              Add record
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/setup/">Profile</Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/settings/taxes/">Fiscal settings</Link>
          </Button>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        {(payload.stats || []).map((stat) => (
          <Card key={stat.label}>
            <CardHeader>
              <p className="text-sm font-medium text-slate-500">{stat.label}</p>
            </CardHeader>
            <CardContent>
              <strong className="text-2xl font-semibold text-slate-950">{stat.value}</strong>
            </CardContent>
          </Card>
        ))}
      </section>

      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">Company areas</h2>
          </CardHeader>
          <CardContent className="grid gap-3 md:grid-cols-2">
            {payload.resources.map((resource) => (
              <Link
                key={resource.slug}
                href={resource.url || `/tracker/company/${resource.slug}/`}
                className="flex items-center justify-between rounded-md border border-slate-200 bg-white px-4 py-3 text-sm hover:bg-slate-50"
              >
                <span className="font-medium text-slate-950">{resource.title}</span>
                <span className="text-slate-500">{resource.count ?? 0}</span>
              </Link>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">Recent records</h2>
          </CardHeader>
          <CardContent className="space-y-3">
            {payload.recentRecords?.length ? (
              payload.recentRecords.map((record) => (
                <Link key={record.id} href={`/tracker/company/records/${record.id}/`} className="block rounded-md border border-slate-200 px-3 py-2 hover:bg-slate-50">
                  <span className="block truncate text-sm font-medium text-slate-950">{record.title}</span>
                  <span className="text-xs text-slate-500">{record.amount ? money(record.amount) : record.subtitle}</span>
                </Link>
              ))
            ) : (
              <div className="flex flex-col items-center gap-3 py-8 text-center text-sm text-slate-500">
                <Building2 className="h-8 w-8 text-slate-400" />
                No records yet.
              </div>
            )}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
