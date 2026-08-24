"use client";

import Link from "next/link";
import { useActionState, useState, type ReactNode } from "react";
import { CircleHelp, Plus, Save, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { Choice, Investment, InvestmentRateChange } from "@/types/xpense";

type InvestmentFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  investmentTypeChoices: Choice[];
  rateModeChoices: Choice[];
  compoundingFrequencyChoices: Choice[];
  statusChoices: Choice[];
  investment?: Investment;
  submitLabel: string;
  translations?: TranslationMap;
};

function fieldError(state: MutationState, name: string) {
  return state.fieldErrors?.[name]?.[0] || null;
}

function Field({
  label,
  help,
  error,
  children,
}: {
  label: string;
  help?: string;
  error?: string | null;
  children: ReactNode;
}) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5">
      <span className="text-sm font-medium text-slate-700">{label}</span>
      <span className="min-h-8 text-xs leading-4 text-slate-500">{help || " "}</span>
      {children}
      {error ? <span className="text-xs text-rose-600">{error}</span> : null}
    </label>
  );
}

const selectClassName = "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";
const textareaClassName = "w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

export function InvestmentForm({
  action,
  investmentTypeChoices,
  rateModeChoices,
  compoundingFrequencyChoices,
  statusChoices,
  investment,
  submitLabel,
  translations,
}: InvestmentFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [rateMode, setRateMode] = useState(investment?.rateMode || "fixed");
  const [compounds, setCompounds] = useState(investment?.interestCompounds ?? true);
  const [compoundingFrequency, setCompoundingFrequency] = useState(investment?.compoundingFrequency || "annually");
  const [rateSchedule, setRateSchedule] = useState<InvestmentRateChange[]>(investment?.rateSchedule || []);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const scheduleEnabled = rateMode !== "fixed";

  function updateRateChange(index: number, key: keyof InvestmentRateChange, value: string) {
    setRateSchedule((items) => items.map((item, itemIndex) => (
      itemIndex === index ? { ...item, [key]: value } : item
    )));
  }

  const serialisedSchedule = scheduleEnabled
    ? JSON.stringify(rateSchedule.filter((item) => item.effectiveDate && item.annualRate !== ""))
    : "[]";

  return (
    <form action={formAction} className="space-y-7">
      {investment ? <input type="hidden" name="investment_id" value={investment.id} /> : null}
      <input type="hidden" name="rate_schedule" value={serialisedSchedule} />
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">
          {state.message}
        </div>
      ) : null}

      <section className="space-y-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-950">{t("investments_details", "Plan details")}</h2>
          <p className="mt-1 text-sm text-slate-600">{t("investments_details_help", "Identify the product and record the amount currently held in it.")}</p>
        </div>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <Field label={t("name", "Name")} error={fieldError(state, "name")}>
            <Input name="name" defaultValue={investment?.name} required />
          </Field>
          <Field label={t("investment_type", "Investment type")} error={fieldError(state, "investment_type")}>
            <select name="investment_type" defaultValue={investment?.investmentType || "savings_certificate"} className={selectClassName} required>
              {investmentTypeChoices.map((choice) => <option key={choice.code} value={choice.code}>{choice.label}</option>)}
            </select>
          </Field>
          <Field label={t("investments_entity", "Institution / entity")} error={fieldError(state, "entity")}>
            <Input name="entity" defaultValue={investment?.entity} required />
          </Field>
          <Field label={t("investments_reference", "Account or policy reference")} help={t("investments_reference_help", "Optional. Do not enter passwords or full security codes.")} error={fieldError(state, "account_reference")}>
            <Input name="account_reference" defaultValue={investment?.accountReference} autoComplete="off" />
          </Field>
          <Field label={t("investments_initial_amount", "Initial capital")} help={t("investments_initial_amount_help", "Amount originally invested, before later gains or losses.")} error={fieldError(state, "initial_amount")}>
            <Input name="initial_amount" type="number" inputMode="decimal" min="0" step="0.01" defaultValue={investment?.initialAmount} required />
          </Field>
          <Field label={t("investments_current_value", "Current value")} help={t("investments_current_value_help", "Latest amount shown by the provider or your own valuation.")} error={fieldError(state, "current_value")}>
            <Input name="current_value" type="number" inputMode="decimal" min="0" step="0.01" defaultValue={investment?.currentValue} required />
          </Field>
          <Field label={t("start_date", "Start date")} error={fieldError(state, "start_date")}>
            <Input name="start_date" type="date" defaultValue={investment?.startDate} required />
          </Field>
          <Field label={t("investments_end_date", "Maturity / end date")} help={t("investments_end_date_help", "Leave empty when the product has no fixed maturity.")} error={fieldError(state, "end_date")}>
            <Input name="end_date" type="date" defaultValue={investment?.endDate || ""} />
          </Field>
          <Field label={t("investments_status", "Status")} error={fieldError(state, "status")}>
            <select name="status" defaultValue={investment?.status || "active"} className={selectClassName}>
              {statusChoices.map((choice) => <option key={choice.code} value={choice.code}>{choice.label}</option>)}
            </select>
          </Field>
        </div>
      </section>

      <section className="border-t border-slate-200 pt-6">
        <div>
          <h2 className="text-lg font-semibold text-slate-950">{t("investments_return", "Return assumptions")}</h2>
          <p className="mt-1 text-sm text-slate-600">{t("investments_return_help", "These values create an estimate only. Keep them aligned with the product conditions.")}</p>
        </div>
        <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <Field label={t("investments_rate_mode", "Rate type")} help={t("investments_rate_mode_help", "Use variable or step when a rate changes over time.")} error={fieldError(state, "rate_mode")}>
            <select name="rate_mode" value={rateMode} onChange={(event) => setRateMode(event.target.value)} className={selectClassName}>
              {rateModeChoices.map((choice) => <option key={choice.code} value={choice.code}>{choice.label}</option>)}
            </select>
          </Field>
          <Field label={t("investments_annual_rate", "Annual interest rate (%)")} help={t("investments_annual_rate_help", "Annual gross rate before the estimated fees and tax below.")} error={fieldError(state, "annual_interest_rate")}>
            <Input name="annual_interest_rate" type="number" inputMode="decimal" step="0.0001" min="-100" defaultValue={investment?.annualInterestRate || "0"} required />
          </Field>
          <Field label={t("investments_compounds", "Interest capitalises")} help={t("investments_compounds_help", "When enabled, the projection reinvests interest into the balance.")} error={fieldError(state, "interest_compounds")}>
            <span className="flex h-11 items-center gap-3 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-700">
              <input name="interest_compounds" type="checkbox" checked={compounds} onChange={(event) => { const next = event.target.checked; setCompounds(next); if (next && compoundingFrequency === "none") setCompoundingFrequency("annually"); }} className="h-4 w-4 accent-emerald-600" />
              {compounds ? t("yes", "Yes") : t("no", "No")}
            </span>
          </Field>
          <Field label={t("investments_frequency", "Capitalisation frequency")} help={t("investments_frequency_help", "How often earned interest joins the invested capital.")} error={fieldError(state, "compounding_frequency")}>
            <select name="compounding_frequency" value={compounds ? compoundingFrequency : "none"} onChange={(event) => setCompoundingFrequency(event.target.value)} disabled={!compounds} className={selectClassName}>
              {compoundingFrequencyChoices.filter((choice) => compounds || choice.code === "none").map((choice) => <option key={choice.code} value={choice.code}>{choice.label}</option>)}
            </select>
          </Field>
          <Field label={t("investments_fee_rate", "Estimated annual fees (%)")} help={t("investments_fee_rate_help", "Ongoing product, management or custody costs expressed yearly.")} error={fieldError(state, "annual_fee_rate")}>
            <Input name="annual_fee_rate" type="number" inputMode="decimal" min="0" max="100" step="0.0001" defaultValue={investment?.annualFeeRate || "0"} />
          </Field>
          <Field label={t("investments_tax_rate", "Estimated tax on return (%)")} help={t("investments_tax_rate_help", "Editable planning estimate. Confirm the actual tax treatment independently.")} error={fieldError(state, "estimated_tax_rate")}>
            <Input name="estimated_tax_rate" type="number" inputMode="decimal" min="0" max="100" step="0.0001" defaultValue={investment?.estimatedTaxRate || "0"} />
          </Field>
        </div>

        {scheduleEnabled ? (
          <div className="mt-5 rounded-md border border-slate-200 bg-slate-50 p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-950">
                  {t("investments_rate_schedule", "Scheduled rate changes")}
                  <CircleHelp className="h-4 w-4 text-slate-400" aria-label={t("investments_rate_schedule_help", "Add a row only when the rate changes.")} />
                </h3>
                <p className="mt-1 text-xs text-slate-600">{t("investments_rate_schedule_help", "Add a row only when the rate changes. The base rate covers the first period.")}</p>
              </div>
              <Button type="button" size="sm" variant="secondary" onClick={() => setRateSchedule((items) => [...items, { effectiveDate: "", annualRate: "" }])}>
                <Plus className="h-4 w-4" />
                {t("investments_add_rate_change", "Add rate change")}
              </Button>
            </div>
            {rateSchedule.length ? (
              <div className="mt-4 space-y-3">
                {rateSchedule.map((change, index) => (
                  <div key={`${change.effectiveDate}-${index}`} className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-end">
                    <Field label={t("investments_effective_date", "Effective date")}>
                      <Input type="date" value={change.effectiveDate} onChange={(event) => updateRateChange(index, "effectiveDate", event.target.value)} />
                    </Field>
                    <Field label={t("investments_annual_rate", "Annual interest rate (%)")}>
                      <Input type="number" inputMode="decimal" step="0.0001" min="-100" value={change.annualRate} onChange={(event) => updateRateChange(index, "annualRate", event.target.value)} />
                    </Field>
                    <Button type="button" variant="secondary" size="icon" className="sm:mb-0" aria-label={t("delete", "Delete")} onClick={() => setRateSchedule((items) => items.filter((_, itemIndex) => itemIndex !== index))}>
                      <Trash2 className="h-4 w-4 text-rose-600" />
                    </Button>
                  </div>
                ))}
              </div>
            ) : <p className="mt-4 text-sm text-slate-500">{t("investments_no_rate_changes", "No rate changes recorded.")}</p>}
            {fieldError(state, "rate_schedule") ? <p className="mt-3 text-xs text-rose-600">{fieldError(state, "rate_schedule")}</p> : null}
          </div>
        ) : null}

        <div className="mt-4 grid gap-4 xl:grid-cols-2">
          <Field label={t("investments_rate_note", "How the rate varies")} help={t("investments_rate_note_help", "For example: linked to Euribor, a loyalty bonus, or a rate shown by the provider.")} error={fieldError(state, "rate_variation_note")}>
            <textarea name="rate_variation_note" defaultValue={investment?.rateVariationNote} rows={3} className={textareaClassName} />
          </Field>
          <Field label={t("notes", "Notes")} help={t("investments_notes_help", "Optional context such as product conditions or review date.")} error={fieldError(state, "notes")}>
            <textarea name="notes" defaultValue={investment?.notes} rows={3} className={textareaClassName} />
          </Field>
        </div>
      </section>

      <div className="rounded-md border-l-4 border-amber-400 bg-amber-50 px-4 py-3 text-sm text-amber-950">
        {t("investments_disclaimer", "Projections are indicative. Confirm rates, fees and tax treatment with the product provider or a qualified adviser.")}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button disabled={pending}>
          <Save className="h-4 w-4" />
          {pending ? t("saving", "Saving") : submitLabel}
        </Button>
        <Button asChild variant="secondary"><Link href="/tracker/investments/">{t("cancel", "Cancel")}</Link></Button>
      </div>
    </form>
  );
}
