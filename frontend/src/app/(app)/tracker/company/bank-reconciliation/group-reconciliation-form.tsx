"use client";

import { Link2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { money } from "@/lib/xpense-format";
import { reconcileCompanyGroupAction } from "@/app/(app)/tracker/company/company-actions";
import type { CompanyBankReconciliationPayload } from "@/types/xpense";

export function GroupReconciliationForm({ payload }: { payload: CompanyBankReconciliationPayload }) {
  const [selectedLines, setSelectedLines] = useState<number[]>([]);
  const [selectedRecords, setSelectedRecords] = useState<number[]>([]);
  const bankTotal = payload.lineRows
    .filter(({ line }) => selectedLines.includes(line.id))
    .reduce((sum, { line }) => sum + Math.round(Number(line.absoluteAmount || line.amount) * 100), 0);
  const recordTotal = payload.pendingRecords
    .filter((record) => selectedRecords.includes(record.id))
    .reduce((sum, record) => sum + Math.round(Number(record.displayAmount || record.totalAmount) * 100), 0);
  const totalsMatch = selectedLines.length > 0 && selectedRecords.length > 0 && bankTotal === recordTotal;
  const toggle = (id: number, selected: number[], setSelected: (value: number[]) => void) => {
    setSelected(selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id]);
  };

  return (
    <form action={reconcileCompanyGroupAction} className="grid gap-5 md:grid-cols-2">
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold text-slate-900">Linhas do extrato</legend>
        <div className="max-h-72 space-y-2 overflow-auto rounded-md border border-slate-200 p-3">
          {payload.lineRows.map(({ line }) => (
            <label key={line.id} className="flex items-start gap-3 rounded p-2 hover:bg-slate-50">
              <input name="line_ids" type="checkbox" value={line.id} checked={selectedLines.includes(line.id)} onChange={() => toggle(line.id, selectedLines, setSelectedLines)} className="mt-1" />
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
              <input name="record_ids" type="checkbox" value={record.id} checked={selectedRecords.includes(record.id)} onChange={() => toggle(record.id, selectedRecords, setSelectedRecords)} className="mt-1" />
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
        <div className="w-full rounded-md border border-slate-200 bg-slate-50 p-3 text-sm">
          <div className="flex flex-wrap justify-between gap-2">
            <span>Total bancário: <strong>{money(String(bankTotal / 100))}</strong></span>
            <span>Total dos movimentos: <strong>{money(String(recordTotal / 100))}</strong></span>
            <span className={totalsMatch ? "font-medium text-emerald-700" : "font-medium text-amber-700"}>
              {totalsMatch ? "Os totais coincidem" : "Selecione movimentos cujo total coincida"}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">Pode associar salário, quilómetros e outros movimentos da aplicação à mesma linha bancária.</p>
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-600">
          <input name="allow_partial" type="checkbox" />
          Registar como parcela quando o total bancário for inferior ao saldo do movimento
        </label>
        <Button type="submit" disabled={!totalsMatch}>
          <Link2 className="h-4 w-4" />
          Reconciliar seleção
        </Button>
      </div>
    </form>
  );
}
