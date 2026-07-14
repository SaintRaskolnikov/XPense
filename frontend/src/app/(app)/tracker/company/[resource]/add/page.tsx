import Link from "next/link";
import { redirect } from "next/navigation";
import { QrCode } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyResourceForm } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { createCompanyResourceAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyForm } from "@/app/(app)/tracker/company/company-form";

type AddCompanyResourcePageProps = {
  params: Promise<{ resource: string }>;
};

export default async function AddCompanyResourcePage({ params }: AddCompanyResourcePageProps) {
  const { resource } = await params;
  const [payload, bootstrap] = await Promise.all([getCompanyResourceForm(resource), getBootstrap()]);
  if (!payload || !payload.resource || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const action = createCompanyResourceAction.bind(null, resource);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company", "Company")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {formatTranslation(translations, "company_add_resource", "Add {resource}", {
              resource: payload.resource.singular,
            })}
          </h1>
        </div>
        {resource === "records" || resource === "documents" ? (
          <Button asChild variant="secondary">
            <Link href="/tracker/company/records/scan/">
              <QrCode className="h-4 w-4" />
              {translate(translations, "company_scan_invoice_qr", "Scan invoice QR")}
            </Link>
          </Button>
        ) : null}
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {translate(translations, "company_details", "Details")}
          </h2>
        </CardHeader>
        <CardContent>
          <CompanyForm
            action={action}
            fields={payload.fields}
            translations={translations}
            submitLabel={formatTranslation(translations, "company_create_resource", "Create {resource}", {
              resource: payload.resource.singular,
            })}
            cancelHref={`/tracker/company/${resource}/`}
          />
        </CardContent>
      </Card>
    </div>
  );
}
