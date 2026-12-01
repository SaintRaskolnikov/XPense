"use client";

import { useActionState, useState } from "react";
import { Calculator, FileSpreadsheet } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";

type MileageMapActionsProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  canExport: boolean;
  employees: Array<{ id: number; label: string }>;
  year: number;
  month: number;
  translations?: TranslationMap;
};

export function MileageMapActions({
  action,
  canExport,
  employees,
  year,
  month,
  translations,
}: MileageMapActionsProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [selectedYear, setSelectedYear] = useState(String(year));
  const [selectedMonth, setSelectedMonth] = useState(String(month));
  const [selectedEmployee, setSelectedEmployee] = useState(String(employees[0]?.id || ""));
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const parsedYear = Number(selectedYear);
  const parsedMonth = Number(selectedMonth);
  const hasValidPeriod = Number.isInteger(parsedYear)
    && parsedYear >= 2000
    && parsedYear <= 2100
    && Number.isInteger(parsedMonth)
    && parsedMonth >= 1
    && parsedMonth <= 12;
  const exportHref = canExport && hasValidPeriod && selectedEmployee
    ? `/tracker/company/export-mileage/${parsedYear}/${parsedMonth}/?employee_id=${encodeURIComponent(selectedEmployee)}`
    : null;

  return (
    <Card>
      <CardHeader>
        <h2 className="text-lg font-semibold text-slate-950">
          {t("company_mileage_monthly_actions", "Monthly mileage")}
        </h2>
        <p className="text-sm text-slate-500">
          {t(
            "company_mileage_monthly_actions_description",
            "Export one mileage map per employee or create one unpaid reimbursement movement per employee for the selected month.",
          )}
        </p>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="space-y-1.5">
            <span className="text-sm font-medium text-slate-700">{t("company_year", "Year")}</span>
            <input
              type="number"
              min="2000"
              max="2100"
              value={selectedYear}
              onChange={(event) => setSelectedYear(event.target.value)}
              className="h-10 w-full rounded-md border border-slate-300 bg-white px-3 text-sm text-slate-950 shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500"
            />
          </label>
          <label className="space-y-1.5">
            <span className="text-sm font-medium text-slate-700">{t("company_month", "Month")}</span>
            <input
              type="number"
              min="1"
              max="12"
              value={selectedMonth}
              onChange={(event) => setSelectedMonth(event.target.value)}
              className="h-10 w-full rounded-md border border-slate-300 bg-white px-3 text-sm text-slate-950 shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500"
            />
          </label>
          <label className="space-y-1.5">
            <span className="text-sm font-medium text-slate-700">
              {t("company_mileage_select_employee", "Employee")}
            </span>
            <select
              value={selectedEmployee}
              onChange={(event) => setSelectedEmployee(event.target.value)}
              className="h-10 w-full rounded-md border border-slate-300 bg-white px-3 text-sm text-slate-950 shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500"
            >
              <option value="">{t("company_mileage_select_employee", "Select an employee")}</option>
              {employees.map((employee) => (
                <option key={employee.id} value={employee.id}>{employee.label}</option>
              ))}
            </select>
          </label>
        </div>

        <div className="flex flex-wrap gap-2">
          {exportHref ? (
            <Button asChild variant="secondary">
              <a href={exportHref} download>
                <FileSpreadsheet className="h-4 w-4" />
                {t("company_mileage_export_excel", "Export employee mileage map (Excel)")}
              </a>
            </Button>
          ) : canExport ? (
            <Button type="button" variant="secondary" disabled>
              <FileSpreadsheet className="h-4 w-4" />
              {t("company_mileage_export_excel", "Export employee mileage map (Excel)")}
            </Button>
          ) : null}
          <form action={formAction}>
            <input type="hidden" name="year" value={selectedYear} />
            <input type="hidden" name="month" value={selectedMonth} />
            <Button type="submit" disabled={pending || !hasValidPeriod}>
              <Calculator className={`h-4 w-4${pending ? " animate-pulse" : ""}`} />
              {pending
                ? t("company_mileage_generating", "Creating reimbursement movements...")
                : t("company_mileage_generate_monthly", "Create monthly reimbursement movements")}
            </Button>
          </form>
        </div>

        {state.status !== "idle" ? (
          <p
            role="status"
            className={`rounded-md px-3 py-2 text-sm ${
              state.status === "error"
                ? "border border-rose-200 bg-rose-50 text-rose-700"
                : "border border-emerald-200 bg-emerald-50 text-emerald-700"
            }`}
          >
            {state.message}
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
