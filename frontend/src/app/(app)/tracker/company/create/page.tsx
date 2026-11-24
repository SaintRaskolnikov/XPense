import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyCreateForm } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { createCompanyAction } from "../company-actions";
import { CompanyForm } from "../company-form";

export default async function CreateCompanyPage() {
  const [bootstrap, payload] = await Promise.all([getBootstrap(), getCompanyCreateForm()]);
  if (!bootstrap || !payload) redirect("/");
  const t = (key: string, fallback: string) => translate(bootstrap.translations, key, fallback);
  return <div className="mx-auto max-w-4xl space-y-6">
    <section>
      <p className="text-sm font-medium text-emerald-700">{t("company", "Company")}</p>
      <h1 className="mt-1 text-3xl font-semibold text-slate-950">{t("company_create_new", "Create company")}</h1>
      <p className="mt-2 text-sm text-slate-600">{t("company_create_new_help", "Create a separate company. It will become the active company.")}</p>
    </section>
    <Card>
      <CardHeader><h2 className="text-lg font-semibold">{t("company_profile", "Company profile")}</h2></CardHeader>
      <CardContent>
        <CompanyForm action={createCompanyAction} fields={payload.fields} translations={bootstrap.translations}
          submitLabel={t("company_create_new", "Create company")} cancelHref="/tracker/company/" />
      </CardContent>
    </Card>
  </div>;
}
