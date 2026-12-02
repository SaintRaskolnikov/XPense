import { ArrowLeft, Landmark } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { getBootstrap, getPersonalBankStatement } from "@/lib/django/bootstrap";
import { money, shortDate } from "@/lib/xpense-format";
import { createPersonalMovementAction } from "@/app/(app)/tracker/personal-bank-actions";
import { PersonalBankImportForm } from "./personal-bank-import-form";

export default async function PersonalBankStatementPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const [payload, bootstrap, filters] = await Promise.all([getPersonalBankStatement(), getBootstrap(), searchParams]);
  if (!payload || !bootstrap) redirect("/");
  return (
    <div className="space-y-6">
      <section className="flex items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-emerald-700">Movimentos bancários</p>
          <h1 className="mt-1 text-3xl font-semibold text-slate-950">Importar extrato pessoal</h1>
          <p className="mt-2 text-sm text-slate-600">Crie movimentos a partir das linhas do extrato, incluindo divisões de uma mesma linha.</p>
        </div>
        <Button asChild variant="secondary"><Link href="/tracker/dashboard/"><ArrowLeft className="h-4 w-4" />Dashboard</Link></Button>
      </section>
      <Card>
        <CardHeader><div className="flex items-center gap-2"><Landmark className="h-5 w-5" /><h2 className="text-lg font-semibold">Importar CSV</h2></div></CardHeader>
        <CardContent className="relative space-y-4">
          <p className="text-sm text-slate-500">Suporta extratos CSV da CGD e XLSX da Revolut. Na Revolut, apenas movimentos concluídos são importados. Valores negativos são despesas; positivos são recebimentos.</p>
          <PersonalBankImportForm />
          {filters.error ? <p role="alert" className="rounded bg-rose-50 p-3 text-sm text-rose-700">{filters.error}</p> : null}
        </CardContent>
      </Card>
      <div className="space-y-4">
        {payload.lines.map((line) => (
          <Card key={line.id}>
            <CardHeader className="flex flex-row items-start justify-between gap-4">
              <div>
                <h2 className="font-semibold text-slate-950">{line.label}</h2>
                <p className="text-sm text-slate-500">{shortDate(line.transactionDate)}{line.reference ? ` · ${line.reference}` : ""}</p>
              </div>
              <strong className={line.isInflow ? "text-emerald-700" : "text-rose-700"}>{money(line.amount)}</strong>
            </CardHeader>
            <CardContent className="space-y-3">
              {line.transactions.length ? (
                <ul className="space-y-1 text-sm text-slate-600">
                  {line.transactions.map((movement) => <li key={movement.id}>{movement.description} · {money(movement.amount)}</li>)}
                </ul>
              ) : null}
              {line.status === "unmatched" ? (
                <form action={createPersonalMovementAction} className="grid gap-3 md:grid-cols-[1fr_10rem_12rem_auto] md:items-end">
                  <input type="hidden" name="line_id" value={line.id} />
                  <label className="text-sm"><span className="mb-1 block text-slate-600">Descrição</span><Input name="description" defaultValue={line.label} required /></label>
                  <label className="text-sm"><span className="mb-1 block text-slate-600">Valor</span><Input name="amount" type="number" min="0.01" step="0.01" defaultValue={line.remainingAmount.replace(/\s|€/g, "").replace(",", ".")} required /></label>
                  <label className="text-sm"><span className="mb-1 block text-slate-600">Categoria</span><select name="category" className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm" required>
                    <option value="">Selecionar</option>
                    {payload.categoryChoices.map((choice) => <option key={choice.code} value={choice.code}>{choice.label}</option>)}
                  </select></label>
                  <Button>Criar movimento</Button>
                </form>
              ) : <span className="text-sm text-slate-500">{line.status === "matched" ? "Movimento criado" : "Ignorada"}</span>}
              {line.status === "unmatched" ? <form action={createPersonalMovementAction}><input type="hidden" name="action" value="ignore" /><input type="hidden" name="line_id" value={line.id} /><Button type="submit" variant="secondary" size="sm">Ignorar linha</Button></form> : null}
            </CardContent>
          </Card>
        ))}
        {!payload.lines.length ? <p className="py-10 text-center text-sm text-slate-500">Ainda não existem movimentos importados.</p> : null}
      </div>
    </div>
  );
}
