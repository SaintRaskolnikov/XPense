"use client";

import Link from "next/link";
import { useActionState, useEffect, useRef } from "react";
import { HelpCircle, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { CompanyField } from "@/types/xpense";

type CompanyFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  fields: CompanyField[];
  submitLabel: string;
  cancelHref: string;
  translations?: TranslationMap;
};

const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

const structuredTextFields = new Set([
  "state_surcharge_brackets",
  "autonomous_taxation_rates",
  "stamp_duty_rates",
  "transaction_tax_defaults",
  "tax_deadline_rules",
  "tax_payment_entities",
  "calculation_basis",
]);

function fieldValue(field: CompanyField) {
  if (Array.isArray(field.value)) {
    return field.value;
  }
  if (typeof field.value === "boolean") {
    return field.value ? "true" : "";
  }
  return String(field.value ?? "");
}

function fieldError(state: MutationState, name: string) {
  return state.fieldErrors?.[name]?.[0] || null;
}

function isStructuredTextField(field: CompanyField) {
  const rawValue = fieldValue(field);
  const value = Array.isArray(rawValue) ? rawValue.join("\n") : rawValue;
  return structuredTextFields.has(field.name) || value.startsWith("{") || value.startsWith("[");
}

function isWideField(field: CompanyField, wide: boolean) {
  return wide || field.type === "textarea" || field.type === "multiselect" || structuredTextFields.has(field.name);
}

export function CompanyForm({ action, fields, submitLabel, cancelHref, translations }: CompanyFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const formRef = useRef<HTMLFormElement>(null);
  const fieldMap = new Map(fields.map((field) => [field.name, field]));
  const isFinancialRecord = fieldMap.has("record_type") && fieldMap.has("amount_without_vat");
  const isDocument = fieldMap.has("document_type") && fieldMap.has("workspace");
  const isEmployee = fieldMap.has("niss") && fieldMap.has("default_gross_salary");
  const isVehicle = fieldMap.has("plate") && fieldMap.has("default_rate_per_km");
  const isInfrastructure = fieldMap.has("location") && fieldMap.has("monthly_cost");
  const isBankAccount = fieldMap.has("iban") && fieldMap.has("current_balance");
  const isCounterparty = fieldMap.has("kind") && fieldMap.has("email") && fieldMap.has("address");
  const isExpenseRule = fieldMap.has("reference_code") && fieldMap.has("default_service_kind");
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  useEffect(() => {
    const form = formRef.current;
    if (!form || !isFinancialRecord) {
      return;
    }
    const amountInput = form.elements.namedItem("amount_without_vat") as HTMLInputElement | null;
    const vatRateInput = form.elements.namedItem("vat_rate") as HTMLSelectElement | null;
    const withholdingRateInput = form.elements.namedItem("withholding_rate") as HTMLSelectElement | null;
    const vatAmountInput = form.elements.namedItem("vat_amount") as HTMLInputElement | null;
    const withholdingAmountInput = form.elements.namedItem("withholding_amount") as HTMLInputElement | null;
    const totalAmountInput = form.elements.namedItem("total_amount") as HTMLInputElement | null;
    const serviceKindInput = form.elements.namedItem("service_kind") as HTMLSelectElement | null;
    if (!amountInput || !vatRateInput || !withholdingRateInput || !vatAmountInput || !withholdingAmountInput || !totalAmountInput) {
      return;
    }
    const parseDecimal = (value: string) => {
      const parsed = Number(String(value || "").replace(",", ".").replace(/[^\d.-]/g, ""));
      return Number.isFinite(parsed) ? parsed : 0;
    };
    const calculate = () => {
      const amount = parseDecimal(amountInput.value);
      let vatRate = parseDecimal(vatRateInput.value);
      const withholdingRate = parseDecimal(withholdingRateInput.value);
      if (serviceKindInput?.value === "medical_act") {
        vatRate = 0;
        if ([...vatRateInput.options].some((option) => option.value === "0.00")) {
          vatRateInput.value = "0.00";
        }
      }
      const vatAmount = amount * vatRate / 100;
      const withholdingAmount = amount * withholdingRate / 100;
      vatAmountInput.value = vatAmount.toFixed(2);
      withholdingAmountInput.value = withholdingAmount.toFixed(2);
      totalAmountInput.value = (amount + vatAmount - withholdingAmount).toFixed(2);
    };
    const inputs = [amountInput, vatRateInput, withholdingRateInput, serviceKindInput].filter(Boolean) as HTMLElement[];
    inputs.forEach((input) => input.addEventListener("input", calculate));
    inputs.forEach((input) => input.addEventListener("change", calculate));
    calculate();
    return () => {
      inputs.forEach((input) => input.removeEventListener("input", calculate));
      inputs.forEach((input) => input.removeEventListener("change", calculate));
    };
  }, [isFinancialRecord, fields]);

  function renderField(field: CompanyField, wide = false) {
    const error = fieldError(state, field.name);
    const common = (
      <>
        <span className="inline-flex max-w-full items-start gap-1.5 text-sm font-medium leading-snug text-slate-700">
          <span className="min-w-0 break-words">{field.label}</span>
          {field.helpText ? (
            <HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true">
              <title>{field.helpText}</title>
            </HelpCircle>
          ) : null}
        </span>
        {field.helpText ? <span className="block text-xs leading-relaxed text-slate-500">{field.helpText}</span> : null}
        {error ? <span className="text-xs text-rose-600">{error}</span> : null}
      </>
    );
    const className = `min-w-0 space-y-1.5 ${isWideField(field, wide) ? "md:col-span-2" : ""}`;

    if (field.type === "textarea") {
      const structured = isStructuredTextField(field);
      return (
        <label key={field.name} className={className}>
          {common}
          <textarea
            name={field.name}
            defaultValue={fieldValue(field)}
            rows={structured ? 8 : 4}
            required={field.required}
            spellCheck={structured ? false : undefined}
            className={`min-h-24 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100 ${structured ? "font-mono leading-relaxed" : ""}`}
          />
        </label>
      );
    }

    if (field.type === "select") {
      return (
        <label key={field.name} className={className}>
          {common}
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

    if (field.type === "multiselect") {
      return (
        <label key={field.name} className={className}>
          {common}
          <select
            name={`${field.name}[]`}
            multiple
            defaultValue={Array.isArray(field.value) ? field.value : []}
            className="min-h-32 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
          >
            {field.choices.map((choice) => (
              <option key={`${field.name}-${choice.code}`} value={choice.code}>
                {choice.label}
              </option>
            ))}
          </select>
        </label>
      );
    }

    if (field.type === "checkbox") {
      return (
        <label key={field.name} className="flex min-h-11 min-w-0 items-center gap-3 self-end rounded-md border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700">
          <input type="hidden" name="__checkbox" value={field.name} />
          <input name={field.name} type="checkbox" defaultChecked={Boolean(field.value)} className="h-4 w-4 shrink-0" />
          <span className="min-w-0 break-words">{field.label}</span>
          {field.helpText ? (
            <HelpCircle className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true">
              <title>{field.helpText}</title>
            </HelpCircle>
          ) : null}
        </label>
      );
    }

    if (field.type === "file") {
      return (
        <label key={field.name} className={className}>
          {common}
          <Input name={field.name} type="file" required={field.required} />
          {field.value ? (
            <span className="block text-xs text-slate-500">
              {t("company_current_file_secure_storage", "Current file is managed by secure Django storage.")}
            </span>
          ) : null}
        </label>
      );
    }

    const calculated = ["vat_amount", "withholding_amount", "total_amount"].includes(field.name);
    return (
      <label key={field.name} className={className}>
        {common}
        <Input
          className="min-w-0"
          name={field.name}
          type={field.type === "number" ? "number" : field.type === "date" ? "date" : "text"}
          step={field.type === "number" ? "0.01" : undefined}
          defaultValue={fieldValue(field)}
          required={field.required}
          readOnly={calculated}
        />
      </label>
    );
  }

  function renderFields(names: string[], wideNames: string[] = []) {
    return names
      .map((name) => fieldMap.get(name))
      .filter(Boolean)
      .map((field) => renderField(field!, wideNames.includes(field!.name)));
  }

  function renderSection(title: string, description: string, names: string[], options: { primary?: boolean; open?: boolean; wideNames?: string[] } = {}) {
    const content = (
      <div className="grid gap-4 md:grid-cols-2">
        {renderFields(names, options.wideNames)}
      </div>
    );
    if (options.primary) {
      return (
        <section className="rounded-md border border-emerald-200 bg-emerald-50/50 p-4">
          <div className="mb-4">
            <h3 className="text-base font-semibold text-slate-950">{title}</h3>
            <p className="text-sm text-slate-600">{description}</p>
          </div>
          {content}
        </section>
      );
    }
    return (
      <details className="rounded-md border border-slate-200 bg-white p-4" open={options.open}>
        <summary className="cursor-pointer text-base font-semibold text-slate-950">
          {title}
          <span className="mt-1 block text-sm font-normal text-slate-500">{description}</span>
        </summary>
        <div className="mt-4">{content}</div>
      </details>
    );
  }

  return (
    <form ref={formRef} action={formAction} className="space-y-5">
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}
      {state.status === "success" ? (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
          {state.message}
        </div>
      ) : null}
      {isFinancialRecord ? (
        <>
          {renderSection(
            t("company_form_section_essentials", "Essentials"),
            t("company_form_section_essentials_desc", "Record movement type, supplier/customer, dates, category, and calculated totals."),
            ["record_type", "description", "category_rule", "category", "counterparty", "issue_date", "amount_without_vat", "vat_rate", "withholding_rate", "total_amount"],
            { primary: true, wideNames: ["description"] },
          )}
          {renderSection(
            t("company_form_section_payment", "Payment and document"),
            t("company_form_section_payment_desc", "Attach payment status, bank account, document, invoice number, and settlement dates."),
            ["payment_status", "payment_date", "due_date", "payment_method", "bank_account", "document", "invoice_number", "series"],
          )}
          {renderSection(
            t("company_form_section_accounting", "Accounting details"),
            t("company_form_section_accounting_desc", "Keep VAT, withholding, cost center, service kind, and accounting status aligned."),
            ["cost_center", "service_kind", "vat_amount", "withholding_amount", "accounting_status"],
          )}
          {renderSection(
            t("company_form_section_scheduling", "Scheduling"),
            t("company_form_section_scheduling_desc", "Turn this record into a scheduled or recurring movement when needed."),
            ["is_scheduled", "scheduled_for", "recurrence", "recurrence_until"],
          )}
          {renderSection(
            t("company_form_section_notes", "Internal notes"),
            t("company_form_section_notes_desc", "Private notes for follow-up and accounting context."),
            ["notes"],
            { wideNames: ["notes"] },
          )}
        </>
      ) : isDocument ? (
        <>
          {renderSection(
            t("company_form_section_document_basics", "Document basics"),
            t("company_form_section_document_basics_desc", "Upload the file and capture the invoice identity first."),
            ["link_record_id", "title", "file", "document_type", "counterparty", "issue_date", "extracted_total"],
            { primary: true, wideNames: ["title"] },
          )}
          {renderSection(
            t("company_form_section_archive", "Archive and accounting"),
            t("company_form_section_archive_desc", "Classify workspace, period, status, tags, supplier NIF, and notes."),
            ["category", "period_month", "invoice_number", "extracted_supplier_nif", "workspace", "tags", "status", "accounting_status", "notes"],
            { wideNames: ["notes"] },
          )}
        </>
      ) : isEmployee ? (
        <>
          {renderSection(
            t("company_form_section_employee_identity", "Employee identity"),
            t("company_form_section_employee_identity_desc", "Create the employee record used by payroll, mileage and access history."),
            ["name", "nif", "niss", "role"],
            { primary: true },
          )}
          {renderSection(
            t("company_form_section_employee_contract", "Contract and payroll"),
            t("company_form_section_employee_contract_desc", "Keep contract type, default salary and active state available for calculators."),
            ["contract_type", "default_gross_salary", "is_active"],
            { open: true },
          )}
          {renderSection(
            t("company_form_section_notes", "Internal notes"),
            t("company_form_section_notes_desc", "Private notes for follow-up and accounting context."),
            ["notes"],
            { wideNames: ["notes"] },
          )}
        </>
      ) : isVehicle ? (
        <>
          {renderSection(
            t("company_form_section_vehicle_identity", "Vehicle identity"),
            t("company_form_section_vehicle_identity_desc", "Register the vehicle used for mileage and vehicle-related expenses."),
            ["label", "plate", "ownership"],
            { primary: true },
          )}
          {renderSection(
            t("company_form_section_vehicle_rates", "Mileage rate"),
            t("company_form_section_vehicle_rates_desc", "Set the default kilometre rate and whether this vehicle is still available."),
            ["default_rate_per_km", "is_active"],
            { open: true },
          )}
          {renderSection(
            t("company_form_section_notes", "Internal notes"),
            t("company_form_section_notes_desc", "Private notes for follow-up and accounting context."),
            ["notes"],
            { wideNames: ["notes"] },
          )}
        </>
      ) : isInfrastructure ? (
        <>
          {renderSection(
            t("company_form_section_infrastructure_identity", "Infrastructure identity"),
            t("company_form_section_infrastructure_identity_desc", "Register offices, equipment, software, parking, and other operational resources."),
            ["label", "kind", "location", "reference"],
            { primary: true, wideNames: ["location"] },
          )}
          {renderSection(
            t("company_form_section_infrastructure_costs", "Cost and status"),
            t("company_form_section_infrastructure_costs_desc", "Track expected monthly cost and whether this infrastructure is still active."),
            ["monthly_cost", "is_active"],
            { open: true },
          )}
          {renderSection(
            t("company_form_section_notes", "Internal notes"),
            t("company_form_section_notes_desc", "Private notes for follow-up and accounting context."),
            ["notes"],
            { wideNames: ["notes"] },
          )}
        </>
      ) : isBankAccount ? (
        <>
          {renderSection(
            t("company_form_section_bank_identity", "Bank account identity"),
            t("company_form_section_bank_identity_desc", "Register the bank, account label and IBAN used in records and reconciliation."),
            ["label", "bank_name", "iban"],
            { primary: true, wideNames: ["iban"] },
          )}
          {renderSection(
            t("company_form_section_bank_balances", "Balances"),
            t("company_form_section_bank_balances_desc", "Set opening/current balances and mark the default account when appropriate."),
            ["opening_balance", "current_balance", "is_default"],
            { open: true },
          )}
          {renderSection(
            t("company_form_section_notes", "Internal notes"),
            t("company_form_section_notes_desc", "Private notes for follow-up and accounting context."),
            ["notes"],
            { wideNames: ["notes"] },
          )}
        </>
      ) : isCounterparty ? (
        <>
          {renderSection(
            t("company_form_section_counterparty_identity", "Entity identity"),
            t("company_form_section_counterparty_identity_desc", "Create customers, suppliers, accountants and public entities used by documents and records."),
            ["kind", "name", "nif"],
            { primary: true },
          )}
          {renderSection(
            t("company_form_section_counterparty_contacts", "Contacts"),
            t("company_form_section_counterparty_contacts_desc", "Keep address and contact channels close to invoices and documents."),
            ["address", "contact", "email"],
            { open: true, wideNames: ["address"] },
          )}
          {renderSection(
            t("company_form_section_notes", "Internal notes"),
            t("company_form_section_notes_desc", "Private notes for follow-up and accounting context."),
            ["notes"],
            { wideNames: ["notes"] },
          )}
        </>
      ) : isExpenseRule ? (
        <>
          {renderSection(
            t("company_form_section_rule_identity", "Rule identity"),
            t("company_form_section_rule_identity_desc", "Name the rule and optional reference used to prefill repeated expenses."),
            ["name", "reference_code", "is_active"],
            { primary: true },
          )}
          {renderSection(
            t("company_form_section_rule_defaults", "Expense defaults"),
            t("company_form_section_rule_defaults_desc", "Configure service kind, cost center, VAT treatment, document requirement and amount."),
            ["default_service_kind", "default_cost_center", "default_vat_treatment", "requires_document", "default_amount"],
            { open: true },
          )}
          {renderSection(
            t("company_form_section_notes", "Internal notes"),
            t("company_form_section_notes_desc", "Private notes for follow-up and accounting context."),
            ["notes"],
            { wideNames: ["notes"] },
          )}
        </>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {fields.map((field) => renderField(field))}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button disabled={pending}>
          <Save className="h-4 w-4" />
          {pending ? t("saving", "Saving") : submitLabel}
        </Button>
        <Button asChild variant="secondary">
          <Link href={cancelHref}>{t("cancel", "Cancel")}</Link>
        </Button>
      </div>
    </form>
  );
}
