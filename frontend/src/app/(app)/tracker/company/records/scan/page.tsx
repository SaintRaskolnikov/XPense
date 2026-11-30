import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyOverview, getCompanyQrPayerOptions } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { CompanyQrScanForm } from "@/app/(app)/tracker/company/records/scan/company-qr-scan-form";

export default async function CompanyReceiptScanPage({ searchParams }: { searchParams: Promise<{ project?: string }> }) {
  const query = await searchParams;
  const [payload, bootstrap] = await Promise.all([getCompanyOverview(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  if (payload.needsSetup) {
    redirect("/tracker/company/setup/");
  }
  if (!payload.profile?.access.canManageRecords || !payload.profile.access.canManageDocuments) {
    redirect("/tracker/company/");
  }
  const payerOptions = await getCompanyQrPayerOptions();
  const translations = bootstrap.translations;
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Lisbon" }).format(new Date());

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_records", "Company records")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_qr_scan_title", "Scan receipt QR")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">{payload.profile?.displayName}</p>
        </div>
        <Button asChild variant="secondary">
          <Link href="/tracker/company/records/">
            <ArrowLeft className="h-4 w-4" />
            {translate(translations, "company_records_title", "Records")}
          </Link>
        </Button>
      </section>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {translate(translations, "company_qr_scan_card_subtitle", "Receipt QR with attached document")}
          </h2>
        </CardHeader>
        <CardContent>
          <CompanyQrScanForm translations={translations} projectId={query.project} companyNipc={payload.profile.nipc} today={today}
            employees={payerOptions.employees}
            accounts={payerOptions.accounts} />
        </CardContent>
      </Card>
    </div>
  );
}
