import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, EyeOff, Link2, Link2Off, Scale } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { getBootstrap, getCompanyBankReconciliation } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { reconcileBankLineAction } from "@/app/(app)/tracker/company/company-actions";
import { BankStatementImportForm } from "@/app/(app)/tracker/company/bank-reconciliation/bank-statement-import-form";
import { GroupReconciliationForm } from "@/app/(app)/tracker/company/bank-reconciliation/group-reconciliation-form";
import { createCompanyRecordFromBankLineAction } from "@/app/(app)/tracker/company/company-actions";
import { FinancialFlowSteps } from "@/components/financial-flow-steps";

export default async function CompanyBankReconciliationPage({ searchParams }: { searchParams: Promise<{ start?: string; end?: string; error?: string; flow?: string }> }) {
  const filters = await searchParams;
  const invalidPeriod = Boolean(filters.start && filters.end && filters.start > filters.end);
  const [payload, bootstrap] = await Promise.all([getCompanyBankReconciliation(invalidPeriod ? {} : filters), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const flow = filters.flow === "service" || filters.flow === "income" || filters.flow === "expense" ? filters.flow : null;

  return (
    <div className="space-y-6">
      {flow ? <FinancialFlowSteps kind={flow} active="reconcile" translations={translations} /> : null}
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_bank_reconciliation_kicker", "Banking")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_bank_reconciliation_title", "Bank reconciliation")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">{payload.profile.displayName}</p>
        </div>
        <Button asChild variant="secondary">
          <Link href="/tracker/company/">
            <ArrowLeft className="h-4 w-4" />
            {translate(translations, "company", "Company")}
          </Link>
        </Button>
      </section>

      <Card>
        <CardContent className="space-y-3 p-4 text-sm text-slate-700">
          <p>{translate(translations, "company_reconcile_how", "Import a CSV statement, choose the period, then match each bank line to the corresponding movement. Suggestions have the same amount and compatible direction and account; dates use the movement's issue, due or payment date. Matching an unpaid expense marks it paid. Unmatching does not undo the payment or change the balance.")}</p>
          <p>{translate(translations, "company_reconcile_csv_help", "Supported files: CGD CSV and Revolut XLSX. CSV columns: date (YYYY-MM-DD or DD/MM/YYYY), description, amount and optional reference. Revolut completed movements are imported. Use negative amounts for payments and positive amounts for receipts. Duplicate imports are skipped.")}</p>
          <p>{translate(translations, "company_reconcile_csv_bank_format", "Bank exports with account details before the header are supported. Movement date, description and amount are read from Data mov., Descrição and Montante; other metadata rows are ignored.")}</p>
          <form action="/tracker/company/bank-reconciliation/" className="flex flex-wrap items-end gap-3">
            <label>{translate(translations, "company_field_start_date", "Start date")}<Input type="date" name="start" defaultValue={filters.start} /></label>
            <label>{translate(translations, "company_field_end_date", "End date")}<Input type="date" name="end" defaultValue={filters.end} /></label>
            <Button type="submit" variant="secondary">{translate(translations, "company_update", "Update")}</Button>
          </form>
          {filters.error ? <p role="alert" className="rounded bg-rose-50 p-3 text-rose-700">{filters.error}</p> : null}
          {invalidPeriod ? <p role="alert" className="rounded bg-rose-50 p-3 text-rose-700">{translate(translations, "company_reconcile_invalid_period", "The start date must be before the end date.")}</p> : null}
        </CardContent>
      </Card>

      {payload.lineRows.length && payload.pendingRecords.length ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">Reconciliação agrupada</h2>
            <p className="text-sm text-slate-500">Uma linha pode pagar vários movimentos e várias linhas podem pagar um movimento. O total selecionado tem de coincidir.</p>
          </CardHeader>
          <CardContent><GroupReconciliationForm payload={payload} /></CardContent>
        </Card>
      ) : null}

      <section className="grid gap-4 md:grid-cols-3">
        {[
          [translate(translations, "company_bank_to_reconcile", "To reconcile"), payload.unmatchedCount],
          [translate(translations, "company_bank_matched", "Matched"), payload.matchedCount],
          [translate(translations, "company_bank_ignored", "Ignored"), payload.ignoredCount],
        ].map(([label, value]) => (
          <Card key={label}>
            <CardHeader>
              <p className="text-sm font-medium text-slate-500">{label}</p>
            </CardHeader>
            <CardContent>
              <strong className="text-3xl font-semibold text-slate-950">{value}</strong>
            </CardContent>
          </Card>
        ))}
      </section>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {translate(translations, "company_bank_import_statement", "Import statement")}
          </h2>
        </CardHeader>
        <CardContent>
          <BankStatementImportForm bankAccounts={payload.bankAccounts} translations={translations} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Scale className="h-5 w-5 text-slate-500" />
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_bank_unmatched_lines", "Unmatched bank lines")}
            </h2>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {payload.lineRows.length ? (
            payload.lineRows.map((row) => (
              <article key={row.line.id} className="rounded-md border border-slate-200 bg-white">
                <div className="grid gap-3 border-b border-slate-100 px-4 py-3 md:grid-cols-[1fr_auto]">
                  <div>
                    <strong className="block text-sm text-slate-950">{row.line.label}</strong>
                    <span className="mt-1 block text-xs text-slate-500">
                      {shortDate(row.line.transactionDate)}
                      {row.line.reference ? ` · ${row.line.reference}` : ""}
                      {row.line.bankAccount ? ` · ${row.line.bankAccount}` : ""}
                    </span>
                  </div>
                  <strong className={row.line.isInflow ? "text-emerald-700" : "text-rose-700"}>
                    {money(row.line.amount)}
                  </strong>
                </div>

                <div className="space-y-2 px-4 py-3">
                  {row.candidates.length ? (
                    row.candidates.map((candidate) => (
                      <form key={`${row.line.id}-${candidate.record.id}-${candidate.settlement?.index ?? "full"}`} action={reconcileBankLineAction} className="grid gap-3 rounded-md bg-slate-50 px-3 py-2 md:grid-cols-[1fr_auto] md:items-center">
                        <input type="hidden" name="action" value="match" />
                        <input type="hidden" name="line_id" value={row.line.id} />
                        <input type="hidden" name="record_id" value={candidate.record.id} />
                        {candidate.settlement ? <input type="hidden" name="settlement_index" value={candidate.settlement.index} /> : null}
                        <input type="hidden" name="start" value={filters.start || ""} />
                        <input type="hidden" name="end" value={filters.end || ""} />
                        <span className="min-w-0">
                          <strong className="block truncate text-sm text-slate-950">{candidate.record.description}</strong>
                          <span className="mt-1 block truncate text-xs text-slate-500">
                            {candidate.settlement ? `${translate(translations, "company_bank_installment", "Installment")} ${candidate.settlement.index + 1} · ${shortDate(candidate.settlement.date)} · ${money(candidate.settlement.amount)} · ` : `${shortDate(candidate.record.issueDate)} · ${money(candidate.record.totalAmount)} · `}{candidate.record.category} · {candidate.score}%
                          </span>
                          {candidate.settlement?.movementId ? <Link className="text-xs text-emerald-700 underline" href={`/tracker/company/records/${candidate.settlement.movementId}/`}>{translate(translations, "company_settlement_view", "View installment movement")}</Link> : null}
                        </span>
                        <Button size="sm" variant="secondary">
                          <Link2 className="h-4 w-4" />
                          {translate(translations, "company_bank_match", "Match")}
                        </Button>
                      </form>
                    ))
                  ) : (
                    <p className="rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-500">
                      {translate(translations, "company_bank_no_candidates", "No automatic candidates. Create or edit the financial record, then refresh.")}
                    </p>
                  )}
                  <details className="rounded-md border border-slate-200 p-3">
                    <summary className="cursor-pointer text-sm font-medium text-slate-700">Criar movimento a partir desta linha</summary>
                    <form action={createCompanyRecordFromBankLineAction} className="mt-3 grid gap-2 sm:grid-cols-[1fr_12rem_auto]">
                      <input type="hidden" name="line_id" value={row.line.id} />
                      <Input name="description" defaultValue={row.line.label} aria-label="Descrição" required />
                      <Input name="category" placeholder="Categoria" aria-label="Categoria" required />
                      <Button size="sm" type="submit">Criar movimento</Button>
                    </form>
                  </details>
                  <form action={reconcileBankLineAction}>
                    <input type="hidden" name="action" value="ignore" />
                    <input type="hidden" name="line_id" value={row.line.id} />
                    <input type="hidden" name="start" value={filters.start || ""} />
                    <input type="hidden" name="end" value={filters.end || ""} />
                    <Button size="sm" variant="secondary">
                      <EyeOff className="h-4 w-4" />
                      {translate(translations, "company_bank_ignore", "Ignore")}
                    </Button>
                  </form>
                </div>
              </article>
            ))
          ) : (
            <div className="px-2 py-8 text-center text-sm text-slate-500">
              {translate(translations, "company_bank_no_unmatched_lines", "No unmatched bank lines")}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">
            {translate(translations, "company_bank_matched_lines", "Matched lines")}
          </h2>
        </CardHeader>
        <CardContent className="divide-y divide-slate-100 p-0">
          {payload.matchedLines.length ? (
            payload.matchedLines.map((line) => (
              <article key={line.id} className="grid gap-3 px-5 py-4 md:grid-cols-[1fr_auto_auto] md:items-center">
                <div>
                  <strong className="block text-sm text-slate-950">{line.label}</strong>
                  <span className="mt-1 block text-xs text-slate-500">
                    {shortDate(line.transactionDate)}
                    {line.matchedRecord ? ` · ${line.matchedRecord.description}` : ""}
                    {line.matchedSettlement ? ` · ${translate(translations, "company_bank_installment", "Installment")} ${line.matchedSettlement.index + 1} · ${shortDate(line.matchedSettlement.date)}` : ""}
                  </span>
                  {line.matchedSettlement?.movementId ? <Link className="text-xs text-emerald-700 underline" href={`/tracker/company/records/${line.matchedSettlement.movementId}/`}>{translate(translations, "company_settlement_view", "View installment movement")}</Link> : null}
                  {line.allocations && line.allocations.length > 1 ? (
                    <ul className="mt-1 text-xs text-slate-500">
                      {line.allocations.map((allocation) => (
                        <li key={allocation.recordId}>
                          {allocation.description} · {money(allocation.amount)}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </div>
                <strong>{money(line.amount)}</strong>
                <form action={reconcileBankLineAction}>
                  <input type="hidden" name="action" value="unmatch" />
                  <input type="hidden" name="line_id" value={line.id} />
                  <input type="hidden" name="start" value={filters.start || ""} />
                  <input type="hidden" name="end" value={filters.end || ""} />
                  <Button size="sm" variant="secondary">
                    <Link2Off className="h-4 w-4" />
                    {translate(translations, "company_bank_unmatch", "Unmatch")}
                  </Button>
                </form>
              </article>
            ))
          ) : (
            <div className="px-5 py-10 text-sm text-slate-500">
              {translate(translations, "company_bank_no_matched_lines", "No matched lines yet")}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
