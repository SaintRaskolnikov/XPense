import { redirect } from "next/navigation";
import Link from "next/link";
import { PlusCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyOverview, getCompanySetupForm } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { saveCompanySetupAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyForm } from "@/app/(app)/tracker/company/company-form";

const structureResourceSlugs = new Set([
  "employees",
  "vehicles",
  "infrastructures",
  "bank-accounts",
  "counterparties",
  "expense-rules",
  "members",
]);

export default async function CompanySetupPage() {
  const [payload, bootstrap, overview] = await Promise.all([
    getCompanySetupForm(),
    getBootstrap(),
    getCompanyOverview(),
  ]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  if (!payload.profile) redirect("/edit-profile/");
  const translations = bootstrap.translations;
  const structureResources = (overview?.resources || []).filter((resource) => structureResourceSlugs.has(resource.slug));

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">
          {translate(translations, "company", "Company")}
        </p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
          {translate(translations, "company_profile", "Company profile")}
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          {translate(translations, "company_profile_form_subtitle", "Legal, fiscal, and accountant details.")}
        </p>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {payload.profile?.displayName || translate(translations, "company_profile", "Company profile")}
          </h2>
        </CardHeader>
        <CardContent>
          <CompanyForm
            action={saveCompanySetupAction}
            fields={payload.fields}
            translations={translations}
            submitLabel={translate(translations, "company_save_profile", "Save profile")}
            cancelHref="/tracker/company/"
          />
        </CardContent>
      </Card>
      {structureResources.length ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_structure_setup", "Company structure")}
            </h2>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_structure_setup_desc", "Create and edit employees, vehicles, accounts, entities, rules and access.")}
            </p>
          </CardHeader>
          <CardContent className="grid gap-3 md:grid-cols-2">
            {structureResources.map((resource) => {
              const listHref = resource.url || `/tracker/company/${resource.slug}/`;
              const addHref = `${listHref.replace(/\/?$/, "/")}add/`;
              return (
                <article key={resource.slug} className="rounded-md border border-slate-200 bg-white p-4">
                  <div className="flex items-start justify-between gap-3">
                    <Link href={listHref} className="min-w-0 hover:text-emerald-700">
                      <h3 className="truncate text-sm font-semibold text-slate-950">{resource.title}</h3>
                      <p className="mt-1 text-xs text-slate-500">
                        {formatTranslation(translations, "company_resource_count", "{count} registered", {
                          count: resource.count || 0,
                        })}
                      </p>
                    </Link>
                    <Button asChild variant="secondary" size="sm">
                      <Link href={addHref}>
                        <PlusCircle className="h-4 w-4" />
                        {translate(translations, "add", "Add")}
                      </Link>
                    </Button>
                  </div>
                </article>
              );
            })}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
