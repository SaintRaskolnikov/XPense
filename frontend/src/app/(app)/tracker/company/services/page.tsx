import { randomUUID } from "crypto";
import { redirect } from "next/navigation";
import Link from "next/link";
import { djangoFetch } from "@/lib/django/client";
import { getBootstrap } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { AllocationEditor, ServiceEditor, ReceiptEditor, ReopenButton } from "./service-forms";
import { reopenService, saveAllocations, saveReceipt, saveService } from "./actions";

export type Service = {
  id: number;
  counterpartyId: number;
  counterparty: string;
  date: string;
  closed: boolean;
  expected: string | null;
  received: string;
  outstanding: string | null;
  procedures: { id: number; description: string; expected: string | null; allocated: string }[];
  receipts: { id: number; amount: string; date: string; account: string; recordId: number; allocations: { procedure: number; amount: string }[] }[];
};
export type ServiceOptions = {
  services: Service[];
  counterparties: { id: number; name: string }[];
  accounts: { id: number; label: string }[];
};

export default async function ServicesPage() {
  const [bootstrap, payload] = await Promise.all([
    getBootstrap(),
    djangoFetch<ServiceOptions | null>("/api/v1/company/services/", {}, { authenticated: true }),
  ]);
  if (!bootstrap || !bootstrap.companyAccess?.canManageRecords || !payload) redirect("/tracker/company/");
  const t = (key: string, fallback: string) => translate(bootstrap.translations, key, fallback);
  const today = new Date().toISOString().slice(0, 10);
  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header>
        <Link href="/tracker/company/" className="text-sm text-emerald-700 underline">{t("company", "Company")}</Link>
        <h1 className="mt-2 text-3xl font-semibold">{t("company_services", "Services provided")}</h1>
        <p className="mt-2 text-sm text-slate-600">{t("company_services_intro", "Track services and receipts without assuming unknown amounts are zero.")}</p>
      </header>
      <section className="rounded-lg border bg-white p-5">
        <h2 className="text-lg font-semibold">{t("company_service_new", "New service")}</h2>
        {payload.counterparties.length ? (
          <ServiceEditor action={saveService.bind(null, null)} counterparties={payload.counterparties} translations={bootstrap.translations} today={today} />
        ) : <Link className="text-emerald-700 underline" href="/tracker/company/counterparties/add/">{t("company_service_add_entity", "Add an entity first")}</Link>}
      </section>
      {([false, true] as const).map((closed) => (
        <section key={String(closed)} className="space-y-3">
          <h2 className="text-xl font-semibold">{closed ? t("company_service_closed", "Settled") : t("company_service_pending", "Awaiting receipt")}</h2>
          {payload.services.filter((service) => service.closed === closed).length === 0 ? <p className="text-sm text-slate-500">{t("company_service_empty", "No services.")}</p> : null}
          {payload.services.filter((service) => service.closed === closed).map((service) => (
            <article key={service.id} className="space-y-4 rounded-lg border bg-white p-5">
              <h3 className="font-semibold">{service.counterparty} · {service.date}</h3>
              <p className="text-sm">{t("company_service_expected", "Expected")}: {service.expected === null ? t("company_service_unknown", "Unknown") : `${service.expected} €`} · {t("company_service_received", "Received")}: {service.received} € · {t("company_service_outstanding", "Outstanding")}: {service.outstanding === null ? t("company_service_unknown", "Unknown") : `${service.outstanding} €`}</p>
              <ul className="space-y-1 text-sm">
                {service.procedures.map((procedure) => <li key={procedure.id}>{procedure.description} · {procedure.expected === null ? t("company_service_unknown", "Unknown") : `${procedure.expected} €`} · {t("company_service_allocated", "Allocated")}: {procedure.allocated} €</li>)}
              </ul>
              {service.receipts.length ? <div className="space-y-2 text-sm">
                <h4 className="font-semibold">{t("company_service_receipts", "Receipts")}</h4>
                {service.receipts.map((receipt) => <div key={receipt.id}>
                  <Link href={`/tracker/company/records/${receipt.recordId}/`} className="text-emerald-700 underline">{receipt.date} · {receipt.amount} € · {receipt.account}</Link>
                  <p className="text-slate-600">{receipt.allocations.length ? receipt.allocations.map((allocation) => `${service.procedures.find((p) => p.id === allocation.procedure)?.description}: ${allocation.amount} €`).join(" · ") : t("company_service_total_only", "Total only (not allocated to procedures)")}</p>
                  <details><summary className="cursor-pointer text-emerald-700">{t("company_service_edit_allocations", "Edit receipt allocations")}</summary>
                    <AllocationEditor action={saveAllocations.bind(null, service.id, receipt.id)} service={service} receipt={receipt} translations={bootstrap.translations} />
                  </details>
                </div>)}
              </div> : null}
              <details><summary className="cursor-pointer text-sm font-medium text-emerald-700">{t("company_service_edit", "Edit service and amounts")}</summary>
                <ServiceEditor action={saveService.bind(null, service.id)} service={service} counterparties={payload.counterparties} translations={bootstrap.translations} today={today} />
              </details>
              {closed ? <ReopenButton action={reopenService.bind(null, service.id)} translations={bootstrap.translations} /> : null}
              {!closed ? <>
                <details><summary className="cursor-pointer text-sm font-medium text-emerald-700">{t("company_service_record_receipt", "Record receipt")}</summary>
                  {payload.accounts.length ? <ReceiptEditor action={saveReceipt.bind(null, service.id)} service={service} accounts={payload.accounts} requestKey={randomUUID()} today={today} translations={bootstrap.translations} /> :
                    <Link href="/tracker/company/bank-accounts/add/" className="text-sm text-emerald-700 underline">{t("company_service_add_account", "Add a bank account first")}</Link>}
                </details>
              </> : null}
            </article>
          ))}
        </section>
      ))}
    </div>
  );
}
