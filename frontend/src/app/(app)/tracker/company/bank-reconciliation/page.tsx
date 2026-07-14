import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, EyeOff, Link2, Link2Off, Scale } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyBankReconciliation } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { reconcileBankLineAction } from "@/app/(app)/tracker/company/company-actions";
import { BankStatementImportForm } from "@/app/(app)/tracker/company/bank-reconciliation/bank-statement-import-form";

export default async function CompanyBankReconciliationPage() {
  const [payload, bootstrap] = await Promise.all([getCompanyBankReconciliation(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;

  return (
    <div className="space-y-6">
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
                      <form key={`${row.line.id}-${candidate.record.id}`} action={reconcileBankLineAction} className="grid gap-3 rounded-md bg-slate-50 px-3 py-2 md:grid-cols-[1fr_auto] md:items-center">
                        <input type="hidden" name="action" value="match" />
                        <input type="hidden" name="line_id" value={row.line.id} />
                        <input type="hidden" name="record_id" value={candidate.record.id} />
                        <span className="min-w-0">
                          <strong className="block truncate text-sm text-slate-950">{candidate.record.description}</strong>
                          <span className="mt-1 block truncate text-xs text-slate-500">
                            {shortDate(candidate.record.issueDate)} · {candidate.record.category} · {money(candidate.record.totalAmount)} · {candidate.score}%
                          </span>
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
                  <form action={reconcileBankLineAction}>
                    <input type="hidden" name="action" value="ignore" />
                    <input type="hidden" name="line_id" value={row.line.id} />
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
                  </span>
                </div>
                <strong>{money(line.amount)}</strong>
                <form action={reconcileBankLineAction}>
                  <input type="hidden" name="action" value="unmatch" />
                  <input type="hidden" name="line_id" value={line.id} />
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
