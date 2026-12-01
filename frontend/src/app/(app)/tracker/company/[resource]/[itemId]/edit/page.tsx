import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyResourceDetail } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { updateCompanyResourceAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyForm } from "@/app/(app)/tracker/company/company-form";

type EditCompanyResourcePageProps = {
  params: Promise<{ resource: string; itemId: string }>;
};

export default async function EditCompanyResourcePage({ params }: EditCompanyResourcePageProps) {
  const { resource, itemId } = await params;
  const [payload, bootstrap] = await Promise.all([getCompanyResourceDetail(resource, itemId), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  if ((resource === "records" && (!payload.profile?.access.canManageRecords || payload.isQrWithholding))
    || (resource === "documents" && !payload.profile?.access.canManageDocuments)) {
    redirect(`/tracker/company/${resource}/${itemId}/`);
  }
  const translations = bootstrap.translations;
  const action = updateCompanyResourceAction.bind(null, resource, Number(itemId));

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{payload.resource.title}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
          {formatTranslation(translations, "company_edit_resource", "Edit {resource}", {
            resource: payload.item.title,
          })}
        </h1>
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
            preserveQrAmounts={payload.isQrInvoice}
            translations={translations}
            companyNipc={payload.profile?.nipc || ""}
            canManageDocuments={Boolean(payload.profile?.access.canManageDocuments)}
            submitLabel={translate(translations, "company_save_changes", "Save changes")}
            cancelHref={`/tracker/company/${resource}/${itemId}/`}
          />
        </CardContent>
      </Card>
    </div>
  );
}
