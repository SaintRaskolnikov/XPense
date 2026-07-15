import Link from "next/link";
import { redirect } from "next/navigation";
import { Copy, Download, Edit, Link2, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyResourceDetail } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { linkCompanyDocumentAction, payCompanyObligationAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyDocumentLinkForm } from "@/app/(app)/tracker/company/company-document-link-form";
import { CompanyObligationPaymentForm } from "@/app/(app)/tracker/company/company-obligation-payment-form";

type CompanyResourceDetailPageProps = {
  params: Promise<{ resource: string; itemId: string }>;
};

export default async function CompanyResourceDetailPage({ params }: CompanyResourceDetailPageProps) {
  const { resource, itemId } = await params;
  const [payload, bootstrap] = await Promise.all([getCompanyResourceDetail(resource, itemId), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const documentLinkAction = linkCompanyDocumentAction.bind(null, Number(itemId));
  const obligationPaymentAction = payCompanyObligationAction.bind(null, Number(itemId));

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{payload.resource.title}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{payload.item.title}</h1>
          <p className="mt-2 text-sm text-slate-600">{payload.item.subtitle}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {payload.documentLinking?.downloadUrl ? (
            <Button asChild variant="secondary">
              <a href={payload.documentLinking.downloadUrl} download>
                <Download className="h-4 w-4" />
                {translate(translations, "download", "Download")}
              </a>
            </Button>
          ) : null}
          <Button asChild>
            <Link href={`/tracker/company/${resource}/${itemId}/edit/`}>
              <Edit className="h-4 w-4" />
              {translate(translations, "edit", "Edit")}
            </Link>
          </Button>
          {resource === "records" ? (
            <Button asChild variant="secondary">
              <Link href={`/tracker/company/records/add/?repeat=${itemId}`}>
                <Copy className="h-4 w-4" />
                {translate(translations, "company_repeat_movement", "Repeat")}
              </Link>
            </Button>
          ) : null}
          <Button asChild variant="danger">
            <Link href={`/tracker/company/${resource}/${itemId}/delete/`}>
              <Trash2 className="h-4 w-4" />
              {translate(translations, "delete", "Delete")}
            </Link>
          </Button>
        </div>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {translate(translations, "company_fields", "Fields")}
          </h2>
        </CardHeader>
        <CardContent className="grid gap-4 md:grid-cols-2">
          {payload.fields.map((field) => (
            <div key={field.name} className="rounded-md border border-slate-200 bg-white px-3 py-2">
              <span className="block text-xs font-medium uppercase tracking-wide text-slate-500">{field.label}</span>
              <span className="mt-1 block break-words text-sm text-slate-950">
                {Array.isArray(field.value) ? field.value.join(", ") : String(field.value || "")}
              </span>
            </div>
          ))}
        </CardContent>
      </Card>

      {resource === "obligations" && payload.payment ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_payment_accounting", "Payment and accounting")}
            </h2>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_tax_obligation_form_subtitle", "Track deadlines, statuses, estimated values and proofs.")}
            </p>
          </CardHeader>
          <CardContent>
            <CompanyObligationPaymentForm
              action={obligationPaymentAction}
              payment={payload.payment}
              translations={translations}
            />
          </CardContent>
        </Card>
      ) : null}

      {resource === "documents" && payload.documentLinking ? (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Link2 className="h-5 w-5 text-slate-500" />
              <h2 className="text-lg font-semibold text-slate-950">
                {translate(translations, "company_link_document", "Link document")}
              </h2>
            </div>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_link_document_help", "Connect this file to an existing company movement or fiscal obligation.")}
            </p>
          </CardHeader>
          <CardContent>
            <CompanyDocumentLinkForm
              action={documentLinkAction}
              linking={payload.documentLinking}
              translations={translations}
            />
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
