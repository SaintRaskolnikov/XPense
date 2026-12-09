import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowRight, FileText, QrCode } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyResourceForm } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { createCompanyResourceAction } from "@/app/(app)/tracker/company/company-actions";
import { CompanyForm } from "@/app/(app)/tracker/company/company-form";
import { CompanyDocumentAssociationForm } from "@/app/(app)/tracker/company/company-document-association-form";
import { FinancialFlowSteps } from "@/components/financial-flow-steps";

type AddCompanyResourcePageProps = {
  params: Promise<{ resource: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export default async function AddCompanyResourcePage({ params, searchParams }: AddCompanyResourcePageProps) {
  const { resource } = await params;
  const query = await searchParams;
  const [payload, bootstrap] = await Promise.all([getCompanyResourceForm(resource, query), getBootstrap()]);
  if (!payload || !payload.resource || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const action = createCompanyResourceAction.bind(null, resource);
  const missingDocumentRecords = payload.missingDocumentRecords || [];
  const selectedMissingRecordId = payload.selectedMissingRecordId || null;
  const pageTitle = resource === "records"
    ? translate(translations, "company_add_movement", "Add movement")
    : resource === "documents"
      ? translate(translations, "company_upload_document", "Upload document")
      : formatTranslation(translations, "company_add_resource", "Add {resource}", { resource: payload.resource.singular });
  const submitLabel = resource === "records"
    ? translate(translations, "company_create_movement", "Create movement")
    : formatTranslation(translations, "company_create_resource", "Create {resource}", { resource: payload.resource.singular });
  const flow = query.flow === "service" || query.flow === "income" || query.flow === "expense" ? query.flow : null;
  const nextHref = flow === "service"
    ? "/tracker/company/bank-reconciliation/?flow=service"
    : flow && resource === "records"
    ? `/tracker/company/documents/add/?flow=${flow}`
    : flow && resource === "documents"
      ? `/tracker/company/records/?flow=${flow}&record_type=${flow}`
      : "";

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {flow === "income" || flow === "expense" ? <FinancialFlowSteps kind={flow} active={resource === "documents" ? "document" : "register"} translations={translations} /> : null}
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company", "Company")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {pageTitle}
          </h1>
        </div>
        {resource === "documents" ? (
          <Button asChild variant="secondary">
            <Link href="/tracker/company/records/scan/">
              <QrCode className="h-4 w-4" />
              {translate(translations, "company_scan_invoice_qr", "Scan invoice QR")}
            </Link>
          </Button>
        ) : null}
      </section>
      {payload.repeatedFrom ? (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {translate(translations, "company_repeating_movement_from", "Repeating movement:")} {" "}
          <strong>{payload.repeatedFrom.title}</strong>
        </div>
      ) : null}
      {resource === "documents" ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_missing_document_records", "Movements waiting for documents")}
            </h2>
            <p className="text-sm text-slate-600">
              {translate(
                translations,
                "company_missing_document_records_help",
                "Choose the movement this document belongs to, or open the movement to review it first.",
              )}
            </p>
          </CardHeader>
          <CardContent>
            {missingDocumentRecords.length ? (
              <div className="grid gap-3">
                {missingDocumentRecords.map((record) => {
                  const selected = selectedMissingRecordId === record.id;
                  return (
                    <article
                      key={record.id}
                      className={`rounded-md border p-3 ${
                        selected ? "border-emerald-300 bg-emerald-50" : "border-slate-200 bg-white"
                      }`}
                    >
                      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                        <div className="min-w-0">
                          <div className="flex items-start gap-2">
                            <FileText className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />
                            <div className="min-w-0">
                              <h3 className="truncate text-sm font-semibold text-slate-950">
                                {record.description}
                              </h3>
                              <p className="mt-1 text-xs text-slate-600">
                                {[
                                  shortDate(record.issueDate, bootstrap.user.language),
                                  record.counterparty,
                                  record.recordTypeLabel,
                                  money(record.totalAmount, bootstrap.user.language),
                                ]
                                  .filter(Boolean)
                                  .join(" · ")}
                              </p>
                            </div>
                          </div>
                        </div>
                        <div className="flex shrink-0 flex-wrap gap-2">
                          <Button asChild size="sm" variant={selected ? "default" : "secondary"}>
                            <Link href={record.addDocumentUrl}>
                              <ArrowRight className="h-4 w-4" />
                              {translate(translations, "company_add_document_for_record", "Add document")}
                            </Link>
                          </Button>
                          <Button asChild size="sm" variant="secondary">
                            <Link href={record.url}>
                              {translate(translations, "company_open_record", "Open movement")}
                            </Link>
                          </Button>
                        </div>
                      </div>
                    </article>
                  );
                })}
              </div>
            ) : (
              <p className="rounded-md border border-slate-200 bg-slate-50 p-3 text-sm text-slate-600">
                {translate(translations, "company_no_missing_document_records", "No movements are waiting for documents.")}
              </p>
            )}
          </CardContent>
        </Card>
      ) : null}
      {resource === "documents" && payload.existingDocuments?.length && missingDocumentRecords.length ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_use_existing_document", "Associar um documento existente")}
            </h2>
            <p className="text-sm text-slate-600">
              {translate(
                translations,
                "company_use_existing_document_help",
                "Se o documento já foi carregado, selecione-o sem o carregar novamente.",
              )}
            </p>
          </CardHeader>
          <CardContent>
            <CompanyDocumentAssociationForm
              records={missingDocumentRecords}
              documents={payload.existingDocuments}
              selectedRecordId={selectedMissingRecordId}
              translations={translations}
            />
          </CardContent>
        </Card>
      ) : null}
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {resource === "documents"
              ? translate(translations, "company_create_new_document", "Criar um novo documento")
              : translate(translations, "company_details", "Details")}
          </h2>
        </CardHeader>
        <CardContent>
          <CompanyForm
            action={action}
            fields={payload.fields}
            translations={translations}
            companyNipc={payload.profile?.nipc || ""}
            canManageDocuments={Boolean(payload.profile?.access.canManageDocuments)}
            hiddenFields={nextHref ? { next: nextHref } : undefined}
            documentRecords={resource === "documents" ? missingDocumentRecords : undefined}
            movementOnly={resource === "records"}
            submitLabel={submitLabel}
            cancelHref={`/tracker/company/${resource}/`}
          />
        </CardContent>
      </Card>
    </div>
  );
}
