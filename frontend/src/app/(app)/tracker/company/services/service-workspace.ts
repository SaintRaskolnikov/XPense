import { getBootstrap } from "@/lib/django/bootstrap";
import { djangoFetch } from "@/lib/django/client";
import type { ServiceOptions } from "./page";

export async function getServiceWorkspace() {
  const [bootstrap, payload] = await Promise.all([
    getBootstrap(),
    djangoFetch<ServiceOptions | null>("/api/v1/company/services/", {}, { authenticated: true }),
  ]);
  return { bootstrap, payload };
}

export function getServiceInvoiceOptions(payload: ServiceOptions) {
  return {
    counterparties: payload.counterparties,
    accounts: payload.accounts,
    availableRecords: payload.availableRecords,
    invoices: payload.invoices,
    documents: payload.documents,
    canManageDocuments: payload.canManageDocuments,
    fiscalOptions: payload.fiscalOptions,
  };
}

export function getInvoiceProcedures(payload: ServiceOptions) {
  return payload.services.filter((service) => !service.closed).flatMap((service) =>
    service.procedures.map((procedure) => ({
      id: procedure.id,
      description: procedure.description,
      patientReference: procedure.patientReference,
      expected: procedure.expected,
      allocated: procedure.allocated,
      invoicedPending: procedure.invoicedPending,
      invoiceReserved: procedure.invoiceReserved,
      invoiceTotalReserved: procedure.invoiceTotalReserved,
      date: service.date,
      counterpartyId: service.counterpartyId,
    })),
  );
}

