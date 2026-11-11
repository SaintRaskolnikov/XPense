"use client";

import { useActionState, useMemo, useState } from "react";
import { Calculator, FilePlus2, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import { money } from "@/lib/xpense-format";
import type {
  CompanyFiscalActionState,
} from "@/app/(app)/tracker/company/company-actions";
import type { CompanyFiscalCalculatorPayload, CompanyFiscalCalculationResult } from "@/types/xpense";

type FiscalCalculatorFormProps = {
  payload: CompanyFiscalCalculatorPayload;
  translations?: TranslationMap;
  language?: string;
  calculateAction: (
    previousState: CompanyFiscalActionState,
    formData: FormData,
  ) => Promise<CompanyFiscalActionState>;
  seedAction: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
};

const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

const modes = [
  { code: "transaction", labelKey: "company_fiscal_mode_transaction", fallback: "Transaction" },
  { code: "payroll", labelKey: "company_fiscal_mode_payroll", fallback: "Payroll" },
  { code: "irc", labelKey: "company_fiscal_mode_irc", fallback: "IRC" },
  { code: "autonomous_taxation", labelKey: "company_fiscal_mode_autonomous", fallback: "Autonomous taxation" },
];

function settingString(settings: Record<string, unknown>, key: string, fallback = "") {
  const value = settings[key];
  return typeof value === "string" ? value : fallback;
}

function settingList(settings: Record<string, unknown>, key: string, fallback: string[]) {
  const value = settings[key];
  return Array.isArray(value) ? value.map(String) : fallback;
}

function settingRecord(settings: Record<string, unknown>, key: string) {
  const value = settings[key];
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, string>) : {};
}

function Field({
  label,
  name,
  type = "text",
  defaultValue,
  step,
  min,
}: {
  label: string;
  name: string;
  type?: string;
  defaultValue?: string;
  step?: string;
  min?: string;
}) {
  return (
    <label className="min-w-0 space-y-1.5">
      <span className="block break-words text-sm font-medium leading-snug text-slate-700">{label}</span>
      <Input className="min-w-0" name={name} type={type} defaultValue={defaultValue} step={step} min={min} />
    </label>
  );
}

function ResultBlock({
  result,
  translations,
  language,
}: {
  result?: CompanyFiscalCalculationResult;
  translations?: TranslationMap;
  language?: string;
}) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  if (!result) {
    return (
      <div className="rounded-md border border-slate-200 bg-slate-50 px-4 py-8 text-center text-sm text-slate-500">
        {t("company_fiscal_empty_result", "Run a calculation to see the tax responsibility breakdown.")}
      </div>
    );
  }

  const metrics = [
    [t("company_fiscal_metric_base", "Base"), result.amountWithoutVat || result.taxableBase || result.taxableProfit || result.baseAmount],
    [t("company_fiscal_metric_vat", "VAT"), result.vatAmount],
    [t("company_fiscal_metric_withholding", "Withholding"), result.withholdingAmount],
    [t("company_fiscal_metric_cash", "Net / cash"), result.cashAmount || result.netPaymentAmount],
    [t("company_fiscal_metric_company_cost", "Company cost"), result.totalCompanyCost],
    [t("company_fiscal_metric_total_payable", "Total payable"), result.totalAmount],
  ].filter((row): row is [string, string] => Boolean(row[1]));

  return (
    <div className="space-y-4">
      {metrics.length ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {metrics.map(([label, value]) => (
            <div key={label} className="rounded-md border border-slate-200 bg-white px-3 py-2">
              <p className="text-xs font-medium text-slate-500">{label}</p>
              <strong className="mt-1 block text-lg text-slate-950">{money(value, language)}</strong>
            </div>
          ))}
        </div>
      ) : null}

      <div className="space-y-2">
        {result.components.map((component) => (
          <article key={component.key} className="rounded-md border border-slate-200 bg-white px-4 py-3">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <strong className="text-sm text-slate-950">{component.label}</strong>
                <p className="mt-1 text-xs text-slate-500">
                  {t("company_fiscal_metric_base", "Base")} {money(component.baseAmount, language)} · {component.rate}%
                </p>
              </div>
              <strong className={component.direction === "credit" ? "text-emerald-700" : "text-slate-950"}>
                {money(component.amount, language)}
              </strong>
            </div>
            <dl className="mt-3 grid gap-2 text-xs text-slate-600 sm:grid-cols-2">
              <div>
                <dt className="font-medium text-slate-500">{t("company_fiscal_entity", "Entity")}</dt>
                <dd>{component.entity}</dd>
              </div>
              <div>
                <dt className="font-medium text-slate-500">{t("company_fiscal_responsible", "Responsible")}</dt>
                <dd>{component.responsibleParty}</dd>
              </div>
            </dl>
            {component.notes ? <p className="mt-2 text-xs text-slate-500">{component.notes}</p> : null}
          </article>
        ))}
      </div>
    </div>
  );
}

export function FiscalCalculatorForm({ payload, translations, language, calculateAction, seedAction }: FiscalCalculatorFormProps) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [mode, setMode] = useState("transaction");
  const [calculateState, calculateFormAction, calculating] = useActionState(
    calculateAction,
    initialMutationState as CompanyFiscalActionState,
  );
  const [seedState, seedFormAction, seeding] = useActionState(seedAction, initialMutationState);
  const vatRates = useMemo(() => settingList(payload.settings, "vatRates", ["0.00", "6.00", "13.00", "23.00"]), [payload.settings]);
  const withholdingRates = useMemo(() => settingList(payload.settings, "withholdingRates", ["0.00", "23.00", "25.00", "28.00"]), [payload.settings]);
  const autonomousRates = useMemo(() => settingRecord(payload.settings, "autonomousTaxationRates"), [payload.settings]);
  const autonomousRateLabel = (key: string) => t(`company_fiscal_rate_${key}`, key.replaceAll("_", " "));
  const period = payload.periodSummary.period;

  return (
    <div className="grid min-w-0 gap-5">
      <div className="min-w-0 space-y-5">
        <div className="flex flex-wrap gap-2">
          {modes.map((item) => (
            <button
              key={item.code}
              type="button"
              onClick={() => setMode(item.code)}
              className={`min-h-10 rounded-md border px-3 py-2 text-sm font-medium leading-tight transition ${
                mode === item.code
                  ? "border-emerald-600 bg-emerald-50 text-emerald-800"
                  : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              }`}
            >
              {t(item.labelKey, item.fallback)}
            </button>
          ))}
        </div>

        <form action={calculateFormAction} className="space-y-4">
          <input type="hidden" name="action" value={mode} />
          {calculateState.status === "error" ? (
            <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
              {calculateState.message}
            </div>
          ) : null}

          {mode === "transaction" ? (
            <section className="grid min-w-0 gap-4 md:grid-cols-2">
              <label className="min-w-0 space-y-1.5">
                <span className="block break-words text-sm font-medium leading-snug text-slate-700">{t("company_fiscal_record_type", "Record type")}</span>
                <select name="record_type" className={selectClass} defaultValue="expense">
                  <option value="expense">{t("company_fiscal_record_expense", "Expense / payment")}</option>
                  <option value="income">{t("company_fiscal_record_income", "Income / receipt")}</option>
                </select>
              </label>
              <Field label={t("company_fiscal_amount_without_vat", "Amount without VAT")} name="amount_without_vat" type="number" defaultValue="100.00" step="0.01" min="0" />
              <label className="min-w-0 space-y-1.5">
                <span className="block break-words text-sm font-medium leading-snug text-slate-700">{t("company_fiscal_vat", "VAT")}</span>
                <select name="vat_rate" className={selectClass} defaultValue="23.00">
                  {vatRates.map((rate) => (
                    <option key={rate} value={rate}>{rate}%</option>
                  ))}
                </select>
              </label>
              <label className="min-w-0 space-y-1.5">
                <span className="block break-words text-sm font-medium leading-snug text-slate-700">{t("company_fiscal_withholding", "Withholding")}</span>
                <select name="withholding_rate" className={selectClass} defaultValue="0.00">
                  {withholdingRates.map((rate) => (
                    <option key={rate} value={rate}>{rate}%</option>
                  ))}
                </select>
              </label>
              <label className="min-w-0 space-y-1.5">
                <span className="block break-words text-sm font-medium leading-snug text-slate-700">{t("company_fiscal_vat_treatment", "VAT treatment")}</span>
                <select name="vat_treatment" className={selectClass} defaultValue="standard">
                  <option value="standard">{t("company_fiscal_vat_standard", "Subject to VAT")}</option>
                  <option value="reduced">{t("company_fiscal_vat_reduced", "Reduced/intermediate rate")}</option>
                  <option value="exempt">{t("company_fiscal_vat_exempt", "Exempt")}</option>
                  <option value="exempt_medical">{t("company_fiscal_vat_exempt_medical", "Exempt - medical act")}</option>
                  <option value="not_subject">{t("company_fiscal_vat_not_subject", "Not subject")}</option>
                  <option value="reverse_charge">{t("company_fiscal_vat_reverse_charge", "Reverse charge")}</option>
                </select>
              </label>
              <label className="min-w-0 space-y-1.5">
                <span className="block break-words text-sm font-medium leading-snug text-slate-700">{t("company_fiscal_service_kind", "Nature")}</span>
                <select name="service_kind" className={selectClass} defaultValue="operational">
                  <option value="operational">{t("company_fiscal_service_operational", "Operational")}</option>
                  <option value="medical_act">{t("company_fiscal_service_medical", "Medical act")}</option>
                  <option value="consultation">{t("company_fiscal_service_consultation", "Consultation")}</option>
                  <option value="training">{t("company_fiscal_service_training", "Training")}</option>
                  <option value="independent_service">{t("company_fiscal_service_independent", "Independent service")}</option>
                  <option value="rent">{t("company_fiscal_service_rent", "Rent")}</option>
                  <option value="lease_start">{t("company_fiscal_service_lease_start", "Lease start")}</option>
                  <option value="dividend_distribution">{t("company_fiscal_service_dividend", "Dividend distribution")}</option>
                  <option value="representation">{t("company_fiscal_service_representation", "Representation expenses")}</option>
                  <option value="vehicle_expense">{t("company_fiscal_service_vehicle", "Vehicle expense")}</option>
                  <option value="undocumented_expense">{t("company_fiscal_service_undocumented", "Undocumented expense")}</option>
                  <option value="other">{t("company_fiscal_service_other", "Other")}</option>
                </select>
              </label>
            </section>
          ) : null}

          {mode === "payroll" ? (
            <section className="grid min-w-0 gap-4 md:grid-cols-2">
              <label className="min-w-0 space-y-1.5">
                <span className="block break-words text-sm font-medium leading-snug text-slate-700">{t("company_fiscal_payment_kind", "Payment type")}</span>
                <select name="payment_kind" className={selectClass} defaultValue="salary">
                  <option value="salary">{t("company_fiscal_payment_salary", "Salary")}</option>
                  <option value="management">{t("company_fiscal_payment_management", "Management")}</option>
                  <option value="bonus">{t("company_fiscal_payment_bonus", "Bonus")}</option>
                  <option value="service">{t("company_fiscal_service_other", "Other")}</option>
                </select>
              </label>
              <Field label={t("company_fiscal_gross_amount", "Gross amount")} name="gross_amount" type="number" defaultValue="1000.00" step="0.01" min="0" />
              <Field label={t("company_fiscal_taxable_allowances", "Taxable allowances")} name="taxable_allowances" type="number" defaultValue="0.00" step="0.01" min="0" />
              <Field label={t("company_fiscal_non_taxable_allowances", "Non-taxable allowances")} name="non_taxable_allowances" type="number" defaultValue="0.00" step="0.01" min="0" />
              <Field label={t("company_fiscal_employee_ss", "Employee Social Security (%)")} name="employee_social_security_rate" type="number" defaultValue={settingString(payload.settings, "employeeSocialSecurityRate", "11.00")} step="0.01" min="0" />
              <Field label={t("company_fiscal_employer_ss", "Company Social Security (%)")} name="employer_social_security_rate" type="number" defaultValue={settingString(payload.settings, "employerSocialSecurityRate", "23.75")} step="0.01" min="0" />
              <Field label={t("company_fiscal_irs_withholding", "IRS withholding (%)")} name="withholding_rate" type="number" defaultValue={settingString(payload.settings, "defaultIrsWithholdingRate", "0.00")} step="0.01" min="0" />
              <label className="flex min-h-11 min-w-0 items-center gap-3 self-end rounded-md border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700">
                <input name="subject_to_social_security" type="checkbox" defaultChecked className="h-4 w-4" />
                <span className="min-w-0 break-words">{t("company_fiscal_subject_to_ss", "Subject to Social Security")}</span>
              </label>
            </section>
          ) : null}

          {mode === "irc" ? (
            <section className="grid min-w-0 gap-4 md:grid-cols-2">
              <Field label={t("company_fiscal_taxable_profit", "Estimated taxable profit")} name="taxable_profit" type="number" defaultValue={payload.periodSummary.summary.annualTaxableProfitEstimate} step="0.01" min="0" />
              <label className="flex min-h-11 min-w-0 items-center gap-3 self-end rounded-md border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700">
                <input name="is_sme" type="checkbox" className="h-4 w-4" />
                <span className="min-w-0 break-words">{t("company_fiscal_is_sme", "SME / Small Mid Cap")}</span>
              </label>
              <label className="flex min-h-11 min-w-0 items-center gap-3 self-end rounded-md border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700">
                <input name="is_startup" type="checkbox" className="h-4 w-4" />
                <span className="min-w-0 break-words">{t("company_fiscal_is_eligible_startup", "Eligible startup (12.5% reduced rate)")}</span>
              </label>
            </section>
          ) : null}

          {mode === "autonomous_taxation" ? (
            <section className="grid min-w-0 gap-4 md:grid-cols-2">
              <label className="min-w-0 space-y-1.5">
                <span className="block break-words text-sm font-medium leading-snug text-slate-700">{t("company_fiscal_category", "Category")}</span>
                <select name="category" className={selectClass} defaultValue="private_vehicle_kilometres">
                  {Object.entries(autonomousRates).map(([key, value]) => (
                    <option key={key} value={key}>{autonomousRateLabel(key)} · {value}%</option>
                  ))}
                </select>
              </label>
              <Field label={t("company_fiscal_taxable_base", "Taxable base")} name="base_amount" type="number" defaultValue="100.00" step="0.01" min="0" />
              <Field label={t("company_fiscal_manual_rate", "Optional manual rate (%)")} name="rate" type="number" step="0.01" min="0" />
            </section>
          ) : null}

          <Button disabled={calculating} className="w-full sm:w-auto">
            {calculating ? <Calculator className="h-4 w-4 animate-pulse" /> : <Save className="h-4 w-4" />}
            {calculating ? t("loading", "Loading") : t("company_fiscal_calculate", "Calculate")}
          </Button>
        </form>
      </div>

      <aside className="min-w-0 space-y-4">
        <form action={seedFormAction} className="rounded-md border border-slate-200 bg-slate-50 p-4">
          <input type="hidden" name="year" value={period.year} />
          <input type="hidden" name="month" value={period.month} />
          <p className="text-sm font-semibold text-slate-950">{t("company_fiscal_period_obligations", "Period obligations")}</p>
          <p className="mt-1 text-xs text-slate-500">
            {t("company_fiscal_seed_help", "Create calculated obligations for")} {String(period.month).padStart(2, "0")}/{period.year}.
          </p>
          {seedState.status !== "idle" ? (
            <p className={`mt-3 rounded-md px-3 py-2 text-sm ${seedState.status === "error" ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700"}`}>
              {seedState.message}
            </p>
          ) : null}
          <Button className="mt-4" variant="secondary" disabled={seeding}>
            <FilePlus2 className="h-4 w-4" />
            {seeding ? t("saving", "Saving") : t("company_fiscal_seed", "Generate obligations")}
          </Button>
        </form>

        <ResultBlock result={calculateState.result} translations={translations} language={language} />
      </aside>
    </div>
  );
}
