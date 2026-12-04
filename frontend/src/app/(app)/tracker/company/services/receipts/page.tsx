import { redirect } from "next/navigation";
import { generateUUID } from "@/lib/uuid-generator";
import { FinancialFlowSteps } from "@/components/financial-flow-steps";
import { InvoiceReconciliation } from "../invoice-reconciliation";
import { getInvoiceProcedures, getServiceInvoiceOptions, getServiceWorkspace } from "../service-workspace";

export default async function ServiceReceiptsPage({ searchParams }: { searchParams: Promise<{ invoice_created?: string }> }) {
  const [{ bootstrap, payload }, query] = await Promise.all([getServiceWorkspace(), searchParams]);
  if (!bootstrap || !bootstrap.companyAccess?.canManageRecords || !payload) redirect("/tracker/company/");

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-3xl font-semibold text-slate-950">Registar recebimentos</h1>
        <p className="mt-2 text-sm text-slate-600">Associe o recebimento total ou parcial à fatura e à conta bancária.</p>
      </header>
      <FinancialFlowSteps kind="service" active="payment" translations={bootstrap.translations} />
      {query.invoice_created ? <p role="status" className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">Fatura registada. Agora pode registar o respetivo recebimento.</p> : null}
      <InvoiceReconciliation
        view="receive"
        payload={getServiceInvoiceOptions(payload)}
        procedures={getInvoiceProcedures(payload)}
        translations={bootstrap.translations}
        today={new Date().toISOString().slice(0, 10)}
        requestKey={generateUUID()}
      />
    </div>
  );
}

