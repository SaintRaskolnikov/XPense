import Link from "next/link";
import { Check, ChevronRight } from "lucide-react";
import type { TranslationMap } from "@/lib/i18n";
import { translate } from "@/lib/i18n";

type FlowKind = "service" | "income" | "expense";

const stepsByKind: Record<FlowKind, Array<{ id: string; label: string; fallback: string; href: string }>> = {
  service: [
    { id: "register", label: "Registo", fallback: "Register service", href: "/tracker/company/services/register/" },
    { id: "document", label: "Faturação", fallback: "Invoice", href: "/tracker/company/services/invoices/" },
    { id: "payment", label: "Recebimento", fallback: "Receive payment", href: "/tracker/company/services/receipts/" },
    { id: "reconcile", label: "Reconciliação", fallback: "Reconciliation", href: "/tracker/company/bank-reconciliation/?flow=service" },
  ],
  income: [
    { id: "register", label: "Movimento", fallback: "Register movement", href: "/tracker/company/records/add/?flow=income&record_type=income" },
    { id: "document", label: "Faturação / documento", fallback: "Invoice / document", href: "/tracker/company/documents/add/?flow=income" },
    { id: "payment", label: "Recebimento", fallback: "Receive payment", href: "/tracker/company/records/?flow=income&record_type=income" },
    { id: "reconcile", label: "Reconciliação", fallback: "Reconciliation", href: "/tracker/company/bank-reconciliation/?flow=income" },
  ],
  expense: [
    { id: "register", label: "Despesa", fallback: "Register expense", href: "/tracker/company/records/add/?flow=expense&record_type=expense" },
    { id: "document", label: "Documentação", fallback: "Documentation", href: "/tracker/company/documents/add/?flow=expense" },
    { id: "payment", label: "Pagamento / reembolso", fallback: "Payment / reimbursement", href: "/tracker/company/records/?flow=expense&record_type=expense" },
    { id: "reconcile", label: "Reconciliação", fallback: "Reconciliation", href: "/tracker/company/bank-reconciliation/?flow=expense" },
  ],
};

export function FinancialFlowSteps({
  kind,
  active,
  translations,
}: {
  kind: FlowKind;
  active: string;
  translations?: TranslationMap;
}) {
  const steps = stepsByKind[kind];
  const activeIndex = Math.max(0, steps.findIndex((step) => step.id === active));
  const title = translate(translations, `company_flow_${kind}_title`, kind === "service" ? "Fluxo de serviço prestado" : kind === "income" ? "Fluxo de recebimento" : "Fluxo de despesa");

  return (
    <nav aria-label={translate(translations, "company_financial_flow", "Financial workflow")} className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-4">
      <p className="mb-3 text-xs font-semibold uppercase tracking-normal text-emerald-800">{title}</p>
      <ol className="grid gap-2 sm:grid-cols-4">
        {steps.map((step, index) => {
          const completed = index < activeIndex;
          const current = step.id === active;
          return (
            <li key={step.id} className="min-w-0">
              <Link
                href={step.href}
                aria-current={current ? "step" : undefined}
                className={`flex min-w-0 items-center gap-2 rounded-md border px-3 py-2 text-sm font-medium ${
                  current
                    ? "border-emerald-500 bg-white text-emerald-900 shadow-sm"
                    : completed
                      ? "border-emerald-200 bg-emerald-100/60 text-emerald-800"
                      : "border-emerald-100 bg-white/60 text-slate-600 hover:border-emerald-300 hover:bg-white"
                }`}
              >
                <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs ${completed || current ? "bg-emerald-600 text-white" : "bg-slate-200 text-slate-600"}`}>
                  {completed ? <Check className="h-3.5 w-3.5" /> : index + 1}
                </span>
                <span className="min-w-0 truncate">{step.label}</span>
                <span className="sr-only">{step.fallback}</span>
                {index < steps.length - 1 ? <ChevronRight className="ml-auto hidden h-4 w-4 shrink-0 text-slate-400 lg:block" /> : null}
              </Link>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

