import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getCompanyOverview } from "@/lib/django/bootstrap";
import { CompanyQrScanForm } from "@/app/(app)/tracker/company/records/scan/company-qr-scan-form";

export default async function CompanyReceiptScanPage() {
  const payload = await getCompanyOverview();
  if (!payload) {
    redirect("/");
  }
  if (payload.needsSetup) {
    redirect("/tracker/company/setup/");
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">Company records</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Scan invoice QR</h1>
          <p className="mt-2 text-sm text-slate-600">{payload.profile?.displayName}</p>
        </div>
        <Button asChild variant="secondary">
          <Link href="/tracker/company/records/">
            <ArrowLeft className="h-4 w-4" />
            Records
          </Link>
        </Button>
      </section>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Create from invoice</h2>
        </CardHeader>
        <CardContent>
          <CompanyQrScanForm />
        </CardContent>
      </Card>
    </div>
  );
}
