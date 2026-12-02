"use client";

import { useActionState } from "react";
import { Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState } from "@/lib/django/mutation-state";
import { importPersonalBankStatementAction } from "@/app/(app)/tracker/personal-bank-actions";

export function PersonalBankImportForm() {
  const [state, action, pending] = useActionState(importPersonalBankStatementAction, initialMutationState);
  return (
    <form action={action} className="flex flex-col gap-3 sm:flex-row sm:items-end">
      {state.status !== "idle" ? (
        <p className={`w-full rounded-md px-3 py-2 text-sm sm:absolute ${state.status === "success" ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"}`}>
          {state.message}
        </p>
      ) : null}
      <label className="flex-1 space-y-1.5">
        <span className="text-sm font-medium text-slate-700">Extrato CGD CSV ou Revolut XLSX</span>
        <Input
          name="statement_file"
          type="file"
          accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          required
        />
      </label>
      <Button disabled={pending}>
        <Upload className="h-4 w-4" />
        {pending ? "A importar..." : "Importar"}
      </Button>
    </form>
  );
}
