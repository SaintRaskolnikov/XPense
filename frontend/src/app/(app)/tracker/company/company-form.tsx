"use client";

import Link from "next/link";
import { useActionState, useEffect, useRef } from "react";
import { HelpCircle, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import type { CompanyField } from "@/types/xpense";

type CompanyFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  fields: CompanyField[];
  submitLabel: string;
  cancelHref: string;
};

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

const selectClass =
  "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

export function CompanyForm({ action, fields, submitLabel, cancelHref }: CompanyFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const formRef = useRef<HTMLFormElement>(null);
  const fieldMap = new Map(fields.map((field) => [field.name, field]));
  const isFinancialRecord = fieldMap.has("record_type") && fieldMap.has("amount_without_vat");
  const isDocument = fieldMap.has("document_type") && fieldMap.has("workspace");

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
        <span className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-700">
          {field.label}
          {field.helpText ? (
            <HelpCircle className="h-3.5 w-3.5 text-slate-400" aria-hidden="true">
              <title>{field.helpText}</title>
            </HelpCircle>
          ) : null}
        </span>
        {field.helpText ? <span className="block text-xs text-slate-500">{field.helpText}</span> : null}
        {error ? <span className="text-xs text-rose-600">{error}</span> : null}
      </>
    );
    const className = `space-y-1.5 ${wide || field.type === "textarea" ? "md:col-span-2" : ""}`;

    if (field.type === "textarea") {
      return (
        <label key={field.name} className={className}>
          {common}
          <textarea
            name={field.name}
            defaultValue={fieldValue(field)}
            rows={4}
            required={field.required}
            className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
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
        <label key={field.name} className="space-y-1.5 md:col-span-2">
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
        <label key={field.name} className="flex min-h-11 items-center gap-3 self-end rounded-md border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700">
          <input type="hidden" name="__checkbox" value={field.name} />
          <input name={field.name} type="checkbox" defaultChecked={Boolean(field.value)} className="h-4 w-4" />
          {field.label}
          {field.helpText ? (
            <HelpCircle className="h-3.5 w-3.5 text-slate-400" aria-hidden="true">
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
          {field.value ? <span className="block text-xs text-slate-500">Current file is managed by Django secure storage.</span> : null}
        </label>
      );
    }

    const calculated = ["vat_amount", "withholding_amount", "total_amount"].includes(field.name);
    return (
      <label key={field.name} className={className}>
        {common}
        <Input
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
            "Essentials",
            "Record the movement type, supplier/customer, dates, category, and calculated totals.",
            ["record_type", "description", "category_rule", "category", "counterparty", "issue_date", "amount_without_vat", "vat_rate", "withholding_rate", "total_amount"],
            { primary: true, wideNames: ["description"] },
          )}
          {renderSection(
            "Payment and document",
            "Attach payment status, bank account, document, invoice number, and settlement dates.",
            ["payment_status", "payment_date", "due_date", "payment_method", "bank_account", "document", "invoice_number", "series"],
          )}
          {renderSection(
            "Accounting details",
            "Keep VAT, withholding, cost center, service kind, and accounting status aligned.",
            ["cost_center", "service_kind", "vat_amount", "withholding_amount", "accounting_status"],
          )}
          {renderSection(
            "Scheduling",
            "Turn this record into a scheduled or recurring movement when needed.",
            ["is_scheduled", "scheduled_for", "recurrence", "recurrence_until"],
          )}
          {renderSection("Internal notes", "Private notes for follow-up and accounting context.", ["notes"], { wideNames: ["notes"] })}
        </>
      ) : isDocument ? (
        <>
          {renderSection(
            "Document basics",
            "Upload the file and capture the invoice identity first.",
            ["title", "file", "document_type", "counterparty", "issue_date", "extracted_total"],
            { primary: true, wideNames: ["title"] },
          )}
          {renderSection(
            "Archive and accounting",
            "Classify workspace, period, status, tags, supplier NIF, and notes.",
            ["category", "period_month", "invoice_number", "extracted_supplier_nif", "workspace", "tags", "status", "accounting_status", "notes"],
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
          {pending ? "Saving" : submitLabel}
        </Button>
        <Button asChild variant="secondary">
          <Link href={cancelHref}>Cancel</Link>
        </Button>
      </div>
    </form>
  );
}
