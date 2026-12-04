import { generateUUID } from "@/lib/uuid-generator";
import { redirect } from "next/navigation";
import Link from "next/link";
import { djangoFetch } from "@/lib/django/client";
import { getBootstrap } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { AllocationEditor, ConfirmButton, ServiceEditor, ReceiptEditor, ReopenButton } from "./service-forms";
import { ServiceAnalytics } from "./service-analytics";
import { serviceAnalytics } from "./service-analytics-data";
import { surgicalProcedures } from "./procedure-catalog";
import { deleteService, removeReceipt, reopenService, saveAllocations, saveReceipt, saveService } from "./actions";
import { InvoiceReconciliation } from "./invoice-reconciliation";
import { PaginationControls, type PaginationInfo } from "@/components/pagination-controls";

const surgicalProcedureSet = new Set<string>(surgicalProcedures);

export type Service = {
  id: number;
  counterpartyId: number;
  counterparty: string;
  employeeId: number | null;
  employee: string;
  date: string;
  closed: boolean;
  expected: string | null;
  received: string | null;
  outstanding: string | null;
  procedures: { id: number; description: string; patientReference: string; expected: string | null; allocated: string; invoicedPending: string; invoiceReserved: boolean; invoiceTotalReserved: boolean }[];
  receipts: { id: number; amount: string; date: string; paymentDate: string | null; account: string; recordId: number; createdRecord: boolean; shared: boolean; allocations: { procedure: number; amount: string }[] }[];
  invoiceReceipts: { paymentDate: string | null; allocations: { procedure: number; amount: string }[] }[];
};
export type EditableService = {
  id: number;
  counterpartyId: number;
  employeeId: number | null;
  date: string;
  procedures: Pick<Service["procedures"][number], "id" | "description" | "patientReference" | "expected">[];
};
export type ReceiptService = {
  id: number;
  expected: string | null;
  outstanding: string | null;
  procedures: Pick<Service["procedures"][number], "id" | "description" | "allocated">[];
};
export type AllocationService = {
  id: number;
  procedures: Pick<Service["procedures"][number], "id" | "description">[];
};
export type ServiceOptions = {
  services: Service[];
  employees: { id: number; name: string }[];
  counterparties: { id: number; name: string }[];
  accounts: { id: number; label: string }[];
  availableRecords: { id: number; description: string; counterpartyId: number | null; date: string; paymentDate: string | null; total: string; available: string }[];
  invoices: ServiceInvoice[];
  documents: { id: number; title: string; issueDate: string | null; invoiceNumber: string; extractedTotal: string | null; extractedBase: string | null; extractedVat: string | null; extractedWithholding: string | null }[];
  canManageDocuments: boolean;
  fiscalOptions: { vatRates: { code: string; label: string }[]; withholdingRates: { code: string; label: string }[]; defaultVatRate: string; serviceKinds: { code: string; label: string }[] };
};
export type ServiceInvoice = {
  id: number; counterpartyId: number; counterparty: string; issueDate: string; dueDate: string | null; reference: string;
  base: string; vat: string; total: string; withholding: string; net: string; recordId: number | null; recordDocumentId: number | null; paymentDate: string | null; documentId: number | null;
  bankAccountId: number | null; bankAccountLabel: string | null;
  paymentStatus: "unpaid" | "partial" | "paid"; received: string | null; remaining: string | null; needsServiceKind?: boolean; needsRemainingBeforePayment?: boolean;
  billingMode: "itemized" | "total";
  items: { procedureId: number; serviceId: number; date: string; patientReference: string; description: string; amount: string | null }[];
};

export default async function ServicesPage({ searchParams }: { searchParams: Promise<{ open_page?: string; closed_page?: string; page_size?: string }> }) {
  const query = await searchParams;
  const [bootstrap, payload] = await Promise.all([
    getBootstrap(),
    djangoFetch<ServiceOptions | null>("/api/v1/company/services/", {}, { authenticated: true }),
  ]);
  if (!bootstrap || !bootstrap.companyAccess?.canManageRecords || !payload) redirect("/tracker/company/");
  const t = (key: string, fallback: string) => translate(bootstrap.translations, key, fallback);
  const today = new Date().toISOString().slice(0, 10);
  const formatMoney = (amount: string) => money(amount, bootstrap.user.language);
  const formatDate = (date: string) => shortDate(date, bootstrap.user.language);
  const allowedPageSizes = [5, 10, 20, 50, 100];
  const requestedSize = Number(query.page_size);
  const pageSize = allowedPageSizes.includes(requestedSize) ? requestedSize : 5;
  const paginateServices = (rows: Service[], rawPage?: string) => {
    const numPages = Math.max(1, Math.ceil(rows.length / pageSize));
    const parsedPage = Number(rawPage || 1);
    const page = Math.min(Math.max(Number.isInteger(parsedPage) ? parsedPage : 1, 1), numPages);
    const pagination: PaginationInfo = { page, pageSize, total: rows.length, numPages, hasPrevious: page > 1, hasNext: page < numPages };
    return { rows: rows.slice((page - 1) * pageSize, page * pageSize), pagination };
  };
  const openServices = paginateServices(payload.services.filter((service) => !service.closed), query.open_page);
  const closedServices = paginateServices(payload.services.filter((service) => service.closed), query.closed_page);
  const procedureSuggestions = [...new Set(payload.services.flatMap((service) => service.procedures.map((procedure) => procedure.description)))].filter((description) => !surgicalProcedureSet.has(description));
  const analytics = serviceAnalytics(payload.services);
  const invoiceProcedures = payload.services.filter((service) => !service.closed).flatMap((service) =>
    service.procedures.map((procedure) => ({
      id: procedure.id, description: procedure.description, patientReference: procedure.patientReference,
      expected: procedure.expected, allocated: procedure.allocated, invoicedPending: procedure.invoicedPending,
      invoiceReserved: procedure.invoiceReserved, invoiceTotalReserved: procedure.invoiceTotalReserved,
      date: service.date, counterpartyId: service.counterpartyId,
    })),
  );
  const invoiceOptions = {
    counterparties: payload.counterparties,
    accounts: payload.accounts,
    availableRecords: payload.availableRecords,
    invoices: payload.invoices,
    documents: payload.documents,
    canManageDocuments: payload.canManageDocuments,
    fiscalOptions: payload.fiscalOptions,
  };
  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <Link href="/tracker/company/" className="text-sm font-medium text-emerald-700">{t("company_workspace", "Company workspace")}</Link>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("company_services", "Services provided")}</h1>
          <p className="mt-2 text-sm text-slate-600">{t("company_services_intro", "Track services and receipts without assuming unknown amounts are zero.")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild><Link href="#new-service">{t("company_service_new", "New service")}</Link></Button>
          <Button asChild variant="secondary"><Link href="#service-invoices">{t("company_service_invoice_reconcile", "Invoice and reconcile")}</Link></Button>
          <Button asChild variant="secondary"><Link href="#service-analytics">{t("company_service_chart_title", "Receipts by procedure")}</Link></Button>
          <Button asChild variant="secondary"><Link href="#pending-services">{t("company_service_pending", "Awaiting receipt")}</Link></Button>
        </div>
      </header>
      <Card id="new-service">
        <CardHeader><h2 className="text-lg font-semibold">{t("company_service_new", "New service")}</h2></CardHeader>
        <CardContent>
        {payload.counterparties.length ? (
          <ServiceEditor action={saveService.bind(null, null)} counterparties={payload.counterparties} employees={payload.employees} procedureSuggestions={procedureSuggestions} translations={bootstrap.translations} today={today} />
        ) : <Link className="text-emerald-700 underline" href="/tracker/company/counterparties/add/">{t("company_service_add_entity", "Add an entity first")}</Link>}
        </CardContent>
      </Card>
      <InvoiceReconciliation payload={invoiceOptions} procedures={invoiceProcedures} translations={bootstrap.translations} today={today} requestKey={generateUUID()} />
      <ServiceAnalytics data={analytics} translations={bootstrap.translations} language={bootstrap.user.language} />
      {([false, true] as const).map((closed) => {
        const page = closed ? closedServices : openServices;
        return <section id={closed ? "settled-services" : "pending-services"} key={String(closed)} className="space-y-3">
          <h2 className="text-xl font-semibold">{closed ? t("company_service_closed", "Settled") : t("company_service_pending", "Awaiting receipt")}</h2>
          {page.pagination.total === 0 ? <p className="text-sm text-slate-500">{t("company_service_empty", "No services.")}</p> : null}
          {page.rows.map((service) => (
            <Card id={`service-${service.id}`} key={service.id}>
              <CardHeader>
                <h3 className="font-semibold text-slate-950">{service.counterparty} · {formatDate(service.date)}</h3>
                {service.employee ? <p className="text-sm text-slate-500">{t("company_service_employee", "Performed by")}: {service.employee}</p> : null}
              </CardHeader>
              <CardContent className="space-y-4">
              <p className="text-sm text-slate-700">{t("company_service_expected_base", "Expected before VAT")}: {service.expected === null ? t("company_service_unknown", "Unknown") : formatMoney(service.expected)} · {t("company_service_received", "Received")}: {service.received === null ? t("company_service_unknown", "Unknown") : formatMoney(service.received)} · {t("company_service_outstanding_base", "Outstanding before VAT")}: {service.outstanding === null ? t("company_service_unknown", "Unknown") : formatMoney(service.outstanding)}</p>
              <ul className="space-y-1 text-sm">
                {service.procedures.map((procedure) => <li key={procedure.id}>{procedure.patientReference ? `${procedure.patientReference} · ` : ""}{procedure.description} · {procedure.expected === null ? t("company_service_unknown", "Unknown") : formatMoney(procedure.expected)} · {t("company_service_allocated", "Allocated")}: {formatMoney(procedure.allocated)} · {t("company_service_invoiced_pending", "Invoiced, awaiting payment")}: {formatMoney(procedure.invoicedPending)}</li>)}
              </ul>
              {service.receipts.length ? <div className="space-y-2 text-sm">
                <h4 className="font-semibold">{t("company_service_receipts", "Receipts")}</h4>
                {service.receipts.map((receipt) => <div key={receipt.id}>
                  <Link href={`/tracker/company/records/${receipt.recordId}/`} className="text-emerald-700 underline">{formatDate(receipt.date)} · {formatMoney(receipt.amount)} · {receipt.account}</Link>
                  <p className="text-slate-600">{receipt.allocations.length ? receipt.allocations.map((allocation) => `${service.procedures.find((p) => p.id === allocation.procedure)?.description}: ${formatMoney(allocation.amount)}`).join(" · ") : t("company_service_total_only", "Total only (not allocated to procedures)")}</p>
                  <details><summary className="cursor-pointer text-emerald-700">{t("company_service_edit_allocations", "Edit receipt allocations")}</summary>
                    <AllocationEditor action={saveAllocations.bind(null, service.id, receipt.id)} service={{ id: service.id, procedures: service.procedures.map(({ id, description }) => ({ id, description })) }} receipt={receipt} translations={bootstrap.translations} />
                  </details>
                  <ConfirmButton action={removeReceipt.bind(null, service.id, receipt.id)} label={t("company_service_remove_receipt", "Remove receipt")} confirmLabel={t("company_service_confirm", "I understand and confirm")} message={receipt.createdRecord && !receipt.shared
                    ? t("company_service_remove_created_confirm", "Remove this receipt? Its generated income movement will be deleted, the account balance reversed, and any matched bank line returned to reconciliation. No money is transferred.")
                    : t("company_service_remove_existing_confirm", "Remove this association? The income movement, its balance and any other notes will be preserved.")} />
                </div>)}
              </div> : null}
              <details><summary className="cursor-pointer text-sm font-medium text-emerald-700">{t("company_service_edit", "Edit service and amounts")}</summary>
                <ServiceEditor action={saveService.bind(null, service.id)} service={{ id: service.id, counterpartyId: service.counterpartyId, employeeId: service.employeeId, date: service.date, procedures: service.procedures.map(({ id, description, patientReference, expected }) => ({ id, description, patientReference, expected })) }} counterparties={payload.counterparties} employees={payload.employees} procedureSuggestions={procedureSuggestions} translations={bootstrap.translations} today={today} />
              </details>
              {closed ? <ReopenButton action={reopenService.bind(null, service.id)} translations={bootstrap.translations} /> : null}
              {!closed ? <>
                <details><summary className="cursor-pointer text-sm font-medium text-emerald-700">{t("company_service_record_receipt", "Record receipt")}</summary>
                  <ReceiptEditor action={saveReceipt.bind(null, service.id)} service={{ id: service.id, expected: service.expected, outstanding: service.outstanding, procedures: service.procedures.map(({ id, description, allocated }) => ({ id, description, allocated })) }} accounts={payload.accounts} records={payload.availableRecords.filter((r) => !r.counterpartyId || r.counterpartyId === service.counterpartyId)} requestKey={generateUUID()} today={today} translations={bootstrap.translations} />
                </details>
              </> : null}
              <ConfirmButton action={deleteService.bind(null, service.id)} label={t("company_service_delete", "Delete service note")} confirmLabel={t("company_service_confirm", "I understand and confirm")} message={t("company_service_delete_confirm", "Delete this service note? Its associations will be removed. Income movements created for it will be deleted and their account balances reversed if they are not shared; matched bank lines will return to reconciliation. Existing or shared movements and their other notes will be preserved. No money is transferred.")} />
              </CardContent>
            </Card>
          ))}
          <PaginationControls pagination={page.pagination} basePath="/tracker/company/services/" pageParam={closed ? "closed_page" : "open_page"} query={query} translations={bootstrap.translations} />
        </section>;
      })}
    </div>
  );
}
