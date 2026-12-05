"use client";

import Link from "next/link";
import { useActionState, useState } from "react";
import { Banknote, CheckCircle2, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { initialMutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import { money } from "@/lib/xpense-format";
import type { CompanySalaryEmployee } from "@/types/xpense";
import type { CompanySalaryPaymentActionState } from "@/app/(app)/tracker/company/company-actions";

type SalaryPaymentFormProps = {
  employees: CompanySalaryEmployee[];
  periodLabel: string;
  bankAccount: { label: string; bankName: string } | null;
  bankAccountsUrl: string;
  overtimePolicies: Array<{ code: string; label: string }>;
  periodMonth: string;
  translations?: TranslationMap;
  action: (
    previousState: CompanySalaryPaymentActionState,
    formData: FormData,
  ) => Promise<CompanySalaryPaymentActionState>;
};

const selectClass =
  "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";
const initialSalaryPaymentState: CompanySalaryPaymentActionState = { ...initialMutationState };

export function SalaryPaymentForm({
  employees,
  periodLabel,
  bankAccount,
  bankAccountsUrl,
  overtimePolicies,
  periodMonth,
  translations,
  action,
}: SalaryPaymentFormProps) {
  const [state, formAction, pending] = useActionState(action, initialSalaryPaymentState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const availableEmployees = employees.filter((employee) => employee.status !== "paid");
  const [selectedEmployeeId, setSelectedEmployeeId] = useState(String(availableEmployees[0]?.id || ""));
  const [workedDays, setWorkedDays] = useState("");
  const selectedEmployee = employees.find((employee) => String(employee.id) === selectedEmployeeId);
  const hourlyGross = selectedEmployee?.payBasis === "hourly"
    ? Number(selectedEmployee.hourlyRate) * Number(selectedEmployee.dailyHours) * Number(workedDays || 0)
    : 0;

  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-5">
        <div className="flex items-start gap-3">
          <Banknote className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" aria-hidden="true" />
          <div className="min-w-0">
            <h2 className="text-lg font-semibold text-slate-950">{t("company_salary_payment_title", "Salary payments")}</h2>
            <p className="mt-1 text-sm leading-relaxed text-slate-600">
              {t(
                "company_salary_payment_description",
                "Select an employee to create and pay this month's salary using the configured company rates.",
              )}
            </p>
          </div>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <div className="rounded-md border border-white bg-white px-3 py-2">
            <span className="block text-xs font-medium uppercase tracking-wide text-slate-500">{t("company_salary_period", "Period")}</span>
            <strong className="mt-1 block text-sm text-slate-950">{periodLabel}</strong>
          </div>
          <div className="rounded-md border border-white bg-white px-3 py-2">
            <span className="block text-xs font-medium uppercase tracking-wide text-slate-500">{t("company_salary_default_account", "Payment account")}</span>
            {bankAccount ? (
              <strong className="mt-1 block truncate text-sm text-slate-950">
                {bankAccount.label}{bankAccount.bankName ? ` · ${bankAccount.bankName}` : ""}
              </strong>
            ) : (
              <Link className="mt-1 block text-sm font-medium text-emerald-700 underline" href={bankAccountsUrl}>
                {t("company_salary_no_account", "Create a default bank account first.")}
              </Link>
            )}
          </div>
        </div>

        {state.status === "error" && state.message ? (
          <p className="mt-4 rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{state.message}</p>
        ) : null}
        {state.status === "success" && state.message ? (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-md bg-white px-3 py-2 text-sm text-emerald-700">
            <span className="flex min-w-0 items-center gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{state.message}</span>
            </span>
            {state.paymentRecord?.url || state.nextUrl ? (
              <Button asChild variant="secondary" size="sm">
                <Link href={state.paymentRecord?.url || state.nextUrl || "/tracker/company/records/"}>
                  {t("company_view_payment_record", "View movement")}
                </Link>
              </Button>
            ) : null}
          </div>
        ) : null}

        {bankAccount && availableEmployees.length ? (
          <form action={formAction} className="mt-4 grid gap-3 sm:grid-cols-2 sm:items-end">
            <input type="hidden" name="period_month" value={periodMonth} />
            <label className="min-w-0 space-y-1.5">
              <span className="block min-h-[1.25rem] text-sm font-medium text-slate-700">{t("company_salary_employee", "Employee")}</span>
              <select name="employee" required value={selectedEmployeeId} onChange={(event) => { setSelectedEmployeeId(event.target.value); setWorkedDays(""); }} className={selectClass}>
                <option value="">{t("company_salary_select_employee", "Select an employee")}</option>
                {employees.map((employee) => (
                  <option key={employee.id} value={employee.id} disabled={employee.status === "paid"}>
                    {employee.name} · {employee.payBasis === "hourly" ? `${employee.hourlyRate} €/h` : money(employee.defaultGrossSalary)} · {employee.unpaidOvertimeMinutes ? `${Math.floor(employee.unpaidOvertimeMinutes / 60)}h${String(employee.unpaidOvertimeMinutes % 60).padStart(2, "0")} extra` : ""}{employee.status === "paid" ? ` · ${t("company_salary_paid", "Paid")}` : ""}
                  </option>
                ))}
              </select>
            </label>
            {selectedEmployee?.payBasis === "hourly" ? (
              <label className="min-w-0 space-y-1.5">
                <span className="block min-h-[1.25rem] text-sm font-medium text-slate-700">Dias trabalhados</span>
                <input name="worked_days" type="number" min="0.01" step="0.01" value={workedDays} onChange={(event) => setWorkedDays(event.target.value)} required className={selectClass} />
                <span className="block text-xs text-slate-500">
                  {selectedEmployee.hourlyRate} €/h × {selectedEmployee.dailyHours} h/dia × {workedDays || "0"} dias = {hourlyGross.toFixed(2)} €
                </span>
              </label>
            ) : null}
            <label className="min-w-0 space-y-1.5">
              <span className="block min-h-[1.25rem] text-sm font-medium text-slate-700">{t("company_salary_overtime_policy", "Overtime to pay")}</span>
              <select name="overtime_policy" className={selectClass} defaultValue="base_only">
                {overtimePolicies.map((policy) => <option key={policy.code} value={policy.code}>{t(`company_salary_policy_${policy.code}`, policy.label)}</option>)}
              </select>
            </label>
            <label className="min-w-0 space-y-1.5">
              <span className="block min-h-[1.25rem] text-sm font-medium text-slate-700">{t("company_salary_overtime_cap", "Overtime limit (hours)")}</span>
              <input name="overtime_cap_hours" type="number" min="0.5" step="0.5" placeholder={t("company_salary_overtime_cap_placeholder", "Only used with a limit")} className={selectClass} />
            </label>
            <Button disabled={pending}>
              <Banknote className={`h-4 w-4 ${pending ? "animate-pulse" : ""}`} />
              {pending ? t("loading", "Loading...") : t("company_salary_execute", "Record salary payment")}
            </Button>
          </form>
        ) : null}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2">
          <Users className="h-5 w-5 text-slate-500" aria-hidden="true" />
          <h2 className="text-lg font-semibold text-slate-950">{t("company_salary_employees_title", "Employees")}</h2>
        </div>
        {employees.length ? (
          <div className="mt-4 divide-y divide-slate-100">
            {employees.map((employee) => (
              <div key={employee.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <strong className="block truncate text-sm text-slate-950">{employee.name}</strong>
                  <span className="mt-1 block text-xs text-slate-500">
                    {employee.role} · {employee.payBasis === "hourly"
                      ? `${employee.hourlyRate} €/h · ${employee.dailyHours} h/dia · ${employee.weeklyHours} h/semana`
                      : `${t("company_salary_gross", "Gross salary")} ${money(employee.defaultGrossSalary)}`}
                    {employee.subjectToSocialSecurity ? ` · SS trabalhador ${employee.employeeSocialSecurityRate}%` : " · Isento de Segurança Social"}
                  </span>
                </div>
                <span className={`text-sm font-medium ${employee.status === "paid" ? "text-emerald-700" : employee.status === "overtime_pending" ? "text-amber-700" : "text-slate-500"}`}>
                  {employee.status === "paid" ? t("company_salary_paid", "Paid") : employee.status === "overtime_pending" ? `${t("company_salary_overtime_pending", "Overtime pending")}: ${money(employee.unpaidOvertimeAmount)}` : t("company_salary_available", "Available")}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="mt-3 text-sm text-slate-500">
            {t("company_salary_no_employees", "Create an active employee with a default gross salary first.")} {" "}
            <Link className="font-medium text-emerald-700 underline" href="/tracker/company/employees/add/">
              {t("company_employees_title", "Employees")}
            </Link>
          </p>
        )}
      </section>
    </div>
  );
}
