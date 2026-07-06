import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getCompanySetupForm } from "@/lib/django/bootstrap";
import { saveCompanySetupAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyForm } from "@/app/(app)/tracker/company/company-form";

export default async function CompanySetupPage() {
  const payload = await getCompanySetupForm();
  if (!payload) {
    redirect("/");
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Company</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Company profile</h1>
        <p className="mt-2 text-sm text-slate-600">Legal, fiscal, and accountant details.</p>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.profile?.displayName || "Setup"}</h2>
        </CardHeader>
        <CardContent>
          <CompanyForm
            action={saveCompanySetupAction}
            fields={payload.fields}
            submitLabel="Save profile"
            cancelHref="/tracker/company/"
          />
        </CardContent>
      </Card>
    </div>
  );
}
