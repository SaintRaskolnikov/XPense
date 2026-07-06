import { redirect } from "next/navigation";
import { ArrowDownRight, ArrowUpRight, Scale } from "lucide-react";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getCategoryReport, getIntegratedPosition, getMonthlyReport } from "@/lib/django/bootstrap";
import { money } from "@/lib/xpense-format";

export default async function IntegratedPositionPage() {
  const [position, monthly, categories] = await Promise.all([
    getIntegratedPosition(),
    getMonthlyReport(),
    getCategoryReport(),
  ]);
  if (!position || !monthly || !categories) {
    redirect("/");
  }

  return (
    <div className="space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Reports</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Integrated position</h1>
        <p className="mt-2 text-sm text-slate-600">Year-to-date income, expenses, and category movement for {position.year}.</p>
      </section>

      <section className="grid gap-4 md:grid-cols-4">
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">Income</p>
          </CardHeader>
          <CardContent className="flex items-center gap-3">
            <ArrowUpRight className="h-5 w-5 text-emerald-700" />
            <strong className="text-2xl font-semibold text-slate-950">{money(position.totalIncome)}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">Expenses</p>
          </CardHeader>
          <CardContent className="flex items-center gap-3">
            <ArrowDownRight className="h-5 w-5 text-rose-700" />
            <strong className="text-2xl font-semibold text-slate-950">{money(position.totalExpense)}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">Profit</p>
          </CardHeader>
          <CardContent className="flex items-center gap-3">
            <Scale className="h-5 w-5 text-slate-600" />
            <strong className="text-2xl font-semibold text-slate-950">{money(position.profit)}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">Profit ratio</p>
          </CardHeader>
          <CardContent>
            <strong className="text-2xl font-semibold text-slate-950">{position.profitRatio}%</strong>
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">Monthly balance</h2>
          </CardHeader>
          <CardContent className="p-0">
            <div className="divide-y divide-slate-100">
              {monthly.map((row) => (
                <div key={row.month} className="grid grid-cols-3 gap-3 px-5 py-3 text-sm">
                  <span className="font-medium text-slate-950">{row.month}</span>
                  <span className="text-emerald-700">{money(row.income)}</span>
                  <span className="text-rose-700">{money(row.expense)}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">Expenses by category</h2>
          </CardHeader>
          <CardContent className="p-0">
            {categories.length ? (
              <div className="divide-y divide-slate-100">
                {categories.map((row) => (
                  <div key={row.category} className="grid grid-cols-[1fr_auto] gap-3 px-5 py-3 text-sm">
                    <span className="font-medium text-slate-950">{row.category}</span>
                    <span className="text-slate-700">{money(row.expense)}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="px-5 py-8 text-sm text-slate-500">No category expenses yet.</p>
            )}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
