"use client";

import Link from "next/link";
import { useActionState } from "react";
import { Banknote, Calculator, CalendarCheck, CheckCircle2, HelpCircle, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { CompanyPayrollPaymentActionState } from "@/app/(app)/tracker/company/company-actions";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { CompanyField, CompanyPayrollCalculation, CompanyPayrollResult } from "@/types/xpense";

type PayrollActionState = MutationState & {
  result?: CompanyPayrollResult;
  calculation?: CompanyPayrollCalculation;
  nextUrl?: string;
};

type PayrollCalculatorFormProps = {
  fields: CompanyField[];
  recent: CompanyPayrollCalculation[];
  translations?: TranslationMap;
  action: (previousState: PayrollActionState, formData: FormData) => Promise<PayrollActionState>;
  paymentAction: (
    calculationId: number,
    previousState: CompanyPayrollPaymentActionState,
    formData: FormData,
  ) => Promise<CompanyPayrollPaymentActionState>;
};

const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

function fieldValue(field: CompanyField) {
  if (Array.isArray(field.value)) {
    return field.value[0] || "";
  }
  if (typeof field.value === "boolean") {
    return field.value ? "true" : "";
  }
  return String(field.value ?? "");
}

function isChecked(field: CompanyField) {
  const value = field.value;
  return value === true || value === "true" || value === "True" || value === "1" || value === "on";
}

const initialPayrollState: PayrollActionState = { ...initialMutationState };
const initialPaymentState: CompanyPayrollPaymentActionState = { ...initialMutationState };

function fieldError(state: PayrollActionState, name: string) {
  return state.fieldErrors?.[name]?.[0] || null;
}

function paymentFieldChoices(fields: CompanyField[]) {
  return fields.find((field) => field.name === "bank_account")?.choices.filter((choice) => choice.code) || [];
}

function PayrollPaymentForm({
  calculation,
  fields,
  translations,
  action,
}: {
  calculation: CompanyPayrollCalculation;
  fields: CompanyField[];
  translations?: TranslationMap;
  action: PayrollCalculatorFormProps["paymentAction"];
}) {
  const boundAction = action.bind(null, calculation.id);
  const [state, formAction, pending] = useActionState(boundAction, initialPaymentState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const bankChoices = paymentFieldChoices(fields);
  const paymentUrl = state.paymentRecord?.url || state.nextUrl || `/tracker/company/records/`;

  return (
    <section className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-5 shadow-sm">
      <div className="flex items-start gap-3">
        <Banknote className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" aria-hidden="true" />
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-slate-950">{t("company_payroll_payment_action", "Record salary payment")}</h2>
          <p className="mt-1 text-sm leading-relaxed text-slate-600">
            {t(
              "company_payroll_payment_help",
              "Creates the outgoing movement for the net amount. IRS and Social Security remain separate tax movements.",
            )}
          </p>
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
          <Button asChild variant="secondary" size="sm">
            <Link href={paymentUrl}>{t("company_view_payment_record", "View movement")}</Link>
          </Button>
        </div>
      ) : null}

      {bankChoices.length ? (
        <form action={formAction} className="mt-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
          <label className="min-w-0 space-y-1.5">
            <span className="flex min-h-[2.5rem] items-start text-sm font-medium leading-snug text-slate-700">
              {t("company_field_bank_account", "Bank account")}
            </span>
            <select
              name="bank_account"
              required
              defaultValue={calculation.bankAccountId ? String(calculation.bankAccountId) : ""}
              className={selectClass}
            >
              <option value="">{t("company_select_bank_account", "Select a bank account")}</option>
              {bankChoices.map((choice) => (
                <option key={`payment-bank-${choice.code}`} value={choice.code}>
                  {choice.label}
                </option>
              ))}
            </select>
          </label>
          <Button disabled={pending || state.status === "success"}>
            {pending ? <Calculator className="h-4 w-4 animate-pulse" /> : <Banknote className="h-4 w-4" />}
            {pending ? t("loading", "Loading...") : t("company_payroll_payment_action", "Record salary payment")}
          </Button>
        </form>
      ) : (
        <p className="mt-4 rounded-md bg-white px-3 py-2 text-sm text-slate-600">
          {t("company_payroll_payment_no_accounts", "Create a bank account before recording the payment.")} {" "}
          <Link className="font-medium text-emerald-700 underline" href="/tracker/company/bank-accounts/">
            {t("company_bank_accounts_title", "Bank accounts")}
          </Link>
        </p>
      )}
    </section>
  );
}

export function PayrollCalculatorForm({ fields, recent, translations, action, paymentAction }: PayrollCalculatorFormProps) {
  const [state, formAction, pending] = useActionState(action, initialPayrollState);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  function renderField(field: CompanyField) {
    const error = fieldError(state, field.name);
    const label = (
      <>
        <span className="flex min-h-[2.5rem] max-w-full items-start gap-1.5 text-sm font-medium leading-snug text-slate-700">
          <span className="min-w-0 break-words">{field.label}</span>
          {field.helpText ? (
            <HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true">
              <title>{field.helpText}</title>
            </HelpCircle>
          ) : null}
        </span>
        <span className="block min-h-[2.25rem] text-xs leading-relaxed text-slate-500">{field.helpText}</span>
        {error ? <span className="text-xs text-rose-600">{error}</span> : null}
      </>
    );

    if (field.type === "checkbox") {
      return (
        <label key={field.name} className="flex min-h-11 min-w-0 items-center gap-3 rounded-md border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700">
          <input type="hidden" name="__checkbox" value={field.name} />
          <input name={field.name} type="checkbox" defaultChecked={isChecked(field)} className="h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500" />
          <span className="min-w-0 break-words">{field.label}</span>
        </label>
      );
    }

    if (field.type === "select") {
      return (
        <label key={field.name} className="min-w-0 space-y-1.5">
          {label}
          <select name={field.name} defaultValue={fieldValue(field)} required={field.required} className={selectClass}>
            {field.choices.map((choice) => (
              <option key={`${field.name}-${choice.code}`} value={choice.code}>
                {choice.label}
              </option>
            ))}
          </select>
        </label>
      );
    }

    if (field.type === "textarea") {
      return (
        <label key={field.name} className="min-w-0 space-y-1.5 md:col-span-2">
          {label}
          <textarea
            name={field.name}
            defaultValue={fieldValue(field)}
            rows={3}
            className="min-h-24 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
          />
        </label>
      );
    }

    const inputType = field.type === "number" ? "number" : field.type === "date" ? "date" : "text";
    return (
      <label key={field.name} className="min-w-0 space-y-1.5">
        {label}
        <input
          name={field.name}
          type={inputType}
          defaultValue={fieldValue(field)}
          required={field.required}
          step={field.type === "number" ? "0.01" : undefined}
          min={field.type === "number" ? "0" : undefined}
          className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
        />
      </label>
    );
  }

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
      <form action={formAction} className="space-y-5">
        <div className="grid gap-4 md:grid-cols-2">
          {fields.map((field) => renderField(field))}
        </div>
        {state.status === "error" && state.message ? (
          <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{state.message}</p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Button disabled={pending}>
            {pending ? <Calculator className="h-4 w-4 animate-pulse" /> : <Save className="h-4 w-4" />}
            {pending ? t("loading", "Loading...") : t("calculate", "Calculate")}
          </Button>
          {state.nextUrl ? (
            <Button asChild variant="secondary">
              <Link href={state.nextUrl}>
                <CalendarCheck className="h-4 w-4" />
                {t("company_scheduled", "Scheduled")}
              </Link>
            </Button>
          ) : null}
        </div>
      </form>

      <aside className="space-y-4">
        <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-950">{t("company_calculation", "Calculation")}</h2>
          {state.result ? (
            <div className="mt-4 space-y-3">
              {[
                [t("company_net_to_pay", "Net to pay"), state.result.netPaymentAmount],
                [t("company_cost", "Company cost"), state.result.totalCompanyCost],
                [t("social_security", "Social Security"), state.result.socialSecurityTotal],
                [t("withholding", "Withholding"), state.result.withholdingAmount],
              ].map(([labelText, value]) => (
                <div key={labelText} className="flex items-center justify-between gap-3 rounded-md border border-slate-100 px-3 py-2">
                  <span className="text-sm text-slate-500">{labelText}</span>
                  <strong className="text-sm text-slate-950">€{value}</strong>
                </div>
              ))}
              {state.calculation?.scheduledRecordIds.length ? (
                <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
                  {state.calculation.scheduledRecordIds.length} {t("company_scheduled_records", "scheduled records")}
                </p>
              ) : null}
            </div>
          ) : (
            <p className="mt-2 text-sm text-slate-500">{t("company_payroll_description", "Salaries, management pay and other payments with contributions and withholding.")}</p>
          )}
        </section>

        {state.calculation ? (
          <PayrollPaymentForm
            key={state.calculation.id}
            calculation={state.calculation}
            fields={fields}
            translations={translations}
            action={paymentAction}
          />
        ) : null}

        <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-950">{t("company_recent_calculations", "Recent calculations")}</h2>
          {recent.length ? (
            <div className="mt-4 space-y-2">
              {recent.map((calculation) => (
                <div key={calculation.id} className="rounded-md border border-slate-100 px-3 py-2">
                  <strong className="block truncate text-sm text-slate-950">{calculation.employee || calculation.paymentKindLabel}</strong>
                  <span className="mt-1 block text-xs text-slate-500">
                    {calculation.periodMonth || ""} · €{calculation.netPaymentAmount}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="mt-2 text-sm text-slate-500">{t("company_no_payroll_calculations", "No payroll calculations yet.")}</p>
          )}
        </section>
      </aside>
    </div>
  );
}
