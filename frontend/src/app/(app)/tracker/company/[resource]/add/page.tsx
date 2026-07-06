import Link from "next/link";
import { redirect } from "next/navigation";
import { QrCode } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getCompanyResourceForm } from "@/lib/django/bootstrap";
import { createCompanyResourceAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyForm } from "@/app/(app)/tracker/company/company-form";

type AddCompanyResourcePageProps = {
  params: Promise<{ resource: string }>;
};

export default async function AddCompanyResourcePage({ params }: AddCompanyResourcePageProps) {
  const { resource } = await params;
  const payload = await getCompanyResourceForm(resource);
  if (!payload || !payload.resource) {
    redirect("/");
  }
  const action = createCompanyResourceAction.bind(null, resource);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">Company</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            Add {payload.resource.singular}
          </h1>
        </div>
        {resource === "records" || resource === "documents" ? (
          <Button asChild variant="secondary">
            <Link href="/tracker/company/records/scan/">
              <QrCode className="h-4 w-4" />
              Scan invoice QR
            </Link>
          </Button>
        ) : null}
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Details</h2>
        </CardHeader>
        <CardContent>
          <CompanyForm
            action={action}
            fields={payload.fields}
            submitLabel={`Create ${payload.resource.singular}`}
            cancelHref={`/tracker/company/${resource}/`}
          />
        </CardContent>
      </Card>
    </div>
  );
}
