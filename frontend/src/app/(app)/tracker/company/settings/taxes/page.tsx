import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getCompanyFiscalSettingsForm } from "@/lib/django/bootstrap";
import { saveCompanyFiscalSettingsAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyForm } from "@/app/(app)/tracker/company/company-form";

export default async function CompanyFiscalSettingsPage() {
  const payload = await getCompanyFiscalSettingsForm();
  if (!payload) {
    redirect("/");
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Company</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Fiscal settings</h1>
        <p className="mt-2 text-sm text-slate-600">Rates used by records, mileage, and payroll helpers.</p>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Tax defaults</h2>
        </CardHeader>
        <CardContent>
          <CompanyForm
            action={saveCompanyFiscalSettingsAction}
            fields={payload.fields}
            submitLabel="Save settings"
            cancelHref="/tracker/company/"
          />
        </CardContent>
      </Card>
    </div>
  );
}
