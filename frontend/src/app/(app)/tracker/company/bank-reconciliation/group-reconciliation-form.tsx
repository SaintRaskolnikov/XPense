import { Link2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { money } from "@/lib/xpense-format";
import { reconcileCompanyGroupAction } from "@/app/(app)/tracker/company/company-actions";
import type { CompanyBankReconciliationPayload } from "@/types/xpense";

export function GroupReconciliationForm({ payload }: { payload: CompanyBankReconciliationPayload }) {
  return (
    <form action={reconcileCompanyGroupAction} className="grid gap-5 md:grid-cols-2">
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold text-slate-900">Linhas do extrato</legend>
        <div className="max-h-72 space-y-2 overflow-auto rounded-md border border-slate-200 p-3">
          {payload.lineRows.map(({ line }) => (
            <label key={line.id} className="flex items-start gap-3 rounded p-2 hover:bg-slate-50">
              <input name="line_ids" type="checkbox" value={line.id} className="mt-1" />
              <span className="min-w-0 flex-1 text-sm">
                <strong className="block truncate">{line.label}</strong>
                <span className="text-xs text-slate-500">{line.transactionDate} · {line.bankAccount}</span>
              </span>
              <span className={line.isInflow ? "text-emerald-700" : "text-rose-700"}>{money(line.amount)}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold text-slate-900">Movimentos pendentes</legend>
        <div className="max-h-72 space-y-2 overflow-auto rounded-md border border-slate-200 p-3">
          {payload.pendingRecords.map((record) => (
            <label key={record.id} className="flex items-start gap-3 rounded p-2 hover:bg-slate-50">
              <input name="record_ids" type="checkbox" value={record.id} className="mt-1" />
              <span className="min-w-0 flex-1 text-sm">
                <strong className="block truncate">{record.description}</strong>
                <span className="text-xs text-slate-500">{record.recordTypeLabel} · {record.paymentStatusLabel}</span>
              </span>
              <span>{money(record.displayAmount || record.totalAmount)}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <div className="flex flex-wrap items-center gap-3 md:col-span-2">
        <label className="flex items-center gap-2 text-sm text-slate-600">
          <input name="allow_partial" type="checkbox" />
          Registar como parcela quando o total bancário for inferior ao saldo do movimento
        </label>
        <Button type="submit">
          <Link2 className="h-4 w-4" />
          Reconciliar seleção
        </Button>
      </div>
    </form>
  );
}
