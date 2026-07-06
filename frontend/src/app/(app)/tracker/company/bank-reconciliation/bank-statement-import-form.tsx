"use client";

import { useActionState } from "react";
import { Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { importCompanyBankStatementAction } from "@/app/(app)/tracker/company/company-actions";
import { initialMutationState } from "@/lib/django/mutation-state";
import type { CompanyBankAccount } from "@/types/xpense";

type BankStatementImportFormProps = {
  bankAccounts: CompanyBankAccount[];
};

export function BankStatementImportForm({ bankAccounts }: BankStatementImportFormProps) {
  const [state, formAction, pending] = useActionState(importCompanyBankStatementAction, initialMutationState);

  return (
    <form action={formAction} className="grid gap-4 md:grid-cols-[1fr_1fr_auto] md:items-end">
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700 md:col-span-3">
          {state.message}
        </div>
      ) : null}
      {state.status === "success" ? (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700 md:col-span-3">
          {state.message}
        </div>
      ) : null}
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">Bank account</span>
        <select
          name="bank_account"
          className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
        >
          <option value="">No specific account</option>
          {bankAccounts.map((account) => (
            <option key={account.id} value={account.id}>
              {account.label}
            </option>
          ))}
        </select>
      </label>
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">CSV statement</span>
        <Input name="statement_file" type="file" accept=".csv,text/csv" required />
      </label>
      <Button disabled={pending}>
        <Upload className="h-4 w-4" />
        {pending ? "Importing" : "Import"}
      </Button>
    </form>
  );
}
