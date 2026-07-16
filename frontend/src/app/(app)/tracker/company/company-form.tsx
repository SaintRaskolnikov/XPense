"use client";

import Link from "next/link";
import { useActionState, useEffect, useRef, useState } from "react";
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

type FinancialRecordType = "income" | "expense" | "payroll" | "tax" | "transfer";

const financialRecordSections: Record<FinancialRecordType, {
  essentials: string[];
  payment: string[];
  accounting: string[];
  scheduling: string[];
}> = {
  income: {
    essentials: ["record_type", "description", "counterparty", "project", "issue_date", "due_date", "category", "amount_without_vat", "vat_rate", "withholding_rate", "total_amount"],
    payment: ["payment_status", "payment_date", "payment_method", "bank_account", "document", "invoice_number", "series"],
    accounting: ["cost_center", "service_kind", "vat_amount", "withholding_amount", "accounting_status"],
    scheduling: ["is_scheduled", "scheduled_for", "recurrence", "recurrence_until"],
  },
  expense: {
    essentials: ["record_type", "description", "category_rule", "category", "counterparty", "project", "issue_date", "amount_without_vat", "vat_rate", "withholding_rate", "total_amount"],
    payment: ["payment_status", "payment_date", "due_date", "payment_method", "bank_account", "document", "invoice_number", "series"],
    accounting: ["cost_center", "service_kind", "vat_amount", "withholding_amount", "accounting_status"],
    scheduling: ["is_scheduled", "scheduled_for", "recurrence", "recurrence_until"],
  },
  payroll: {
    essentials: ["record_type", "description", "project", "issue_date", "due_date", "category", "amount_without_vat", "withholding_rate", "total_amount"],
    payment: ["payment_status", "payment_date", "payment_method", "bank_account", "document"],
    accounting: ["cost_center", "withholding_amount", "accounting_status"],
    scheduling: [],
  },
  tax: {
    essentials: ["record_type", "description", "counterparty", "project", "issue_date", "due_date", "category", "amount_without_vat", "total_amount"],
    payment: ["payment_status", "payment_date", "payment_method", "bank_account", "document"],
    accounting: ["cost_center", "accounting_status"],
    scheduling: [],
  },
  transfer: {
    essentials: ["record_type", "description", "project", "issue_date", "category", "amount_without_vat", "total_amount"],
    payment: ["payment_status", "payment_date", "payment_method", "bank_account"],
    accounting: ["cost_center", "accounting_status"],
    scheduling: [],
  },
};

const financialRecordFieldCopy: Record<FinancialRecordType, Record<string, [string, string]>> = {
  income: {
    description: ["company_record_income_description", "Descrição do serviço ou venda"],
    counterparty: ["company_record_income_counterparty", "Cliente / entidade pagadora"],
    category: ["company_record_income_category", "Natureza da receita"],
    amount_without_vat: ["company_record_income_base", "Valor da receita sem IVA"],
    withholding_rate: ["company_record_income_withholding_rate", "Retenção sofrida (%)"],
    withholding_amount: ["company_record_income_withholding_amount", "Retenção sofrida"],
    total_amount: ["company_record_income_total", "Total da receita"],
    payment_status: ["company_record_income_payment_status", "Estado de recebimento"],
    payment_date: ["company_record_income_payment_date", "Data de recebimento"],
    payment_method: ["company_record_income_payment_method", "Método de recebimento"],
    bank_account: ["company_record_income_bank_account", "Conta de recebimento"],
    document: ["company_record_income_document", "Fatura / documento"],
  },
  expense: {
    counterparty: ["company_record_expense_counterparty", "Fornecedor / entidade"],
    category: ["company_record_expense_category", "Natureza da despesa"],
    amount_without_vat: ["company_record_expense_base", "Valor da despesa sem IVA"],
    withholding_rate: ["company_record_expense_withholding_rate", "Retenção na fonte (%)"],
    withholding_amount: ["company_record_expense_withholding_amount", "Retenção a entregar"],
    total_amount: ["company_record_expense_total", "Total a pagar"],
    payment_status: ["company_record_expense_payment_status", "Estado do pagamento"],
    payment_date: ["company_record_expense_payment_date", "Data de pagamento"],
    bank_account: ["company_record_expense_bank_account", "Conta de pagamento"],
  },
  payroll: {
    description: ["company_record_payroll_description", "Descrição da remuneração"],
    category: ["company_record_payroll_category", "Tipo de remuneração"],
    amount_without_vat: ["company_record_payroll_gross", "Remuneração bruta"],
    withholding_rate: ["company_record_payroll_withholding_rate", "Retenção IRS (%)"],
    withholding_amount: ["company_record_payroll_withholding_amount", "IRS retido"],
    total_amount: ["company_record_payroll_net", "Valor líquido a pagar"],
    payment_status: ["company_record_payroll_payment_status", "Estado do pagamento"],
    payment_date: ["company_record_payroll_payment_date", "Data de pagamento"],
    payment_method: ["company_record_payroll_payment_method", "Método de pagamento"],
    bank_account: ["company_record_payroll_bank_account", "Conta de pagamento"],
    document: ["company_record_payroll_document", "Recibo de vencimento / comprovativo"],
  },
  tax: {
    counterparty: ["company_record_tax_counterparty", "Entidade fiscal"],
    category: ["company_record_tax_category", "Tipo de imposto ou contribuição"],
    amount_without_vat: ["company_record_tax_amount", "Valor do imposto"],
    total_amount: ["company_record_tax_total", "Valor a pagar"],
    payment_status: ["company_record_tax_payment_status", "Estado do pagamento"],
    payment_date: ["company_record_tax_payment_date", "Data de pagamento"],
    payment_method: ["company_record_tax_payment_method", "Método de pagamento"],
    bank_account: ["company_record_tax_bank_account", "Conta de pagamento"],
    document: ["company_record_tax_document", "Declaração / comprovativo"],
  },
  transfer: {
    category: ["company_record_transfer_category", "Referência da transferência"],
    amount_without_vat: ["company_record_transfer_amount", "Valor transferido"],
    total_amount: ["company_record_transfer_total", "Valor transferido"],
    payment_status: ["company_record_transfer_status", "Estado da transferência"],
    payment_date: ["company_record_transfer_date", "Data da transferência"],
    payment_method: ["company_record_transfer_payment_method", "Conta destino / referência"],
    bank_account: ["company_record_transfer_bank_account", "Conta de origem"],
  },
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
  const [recordType, setRecordType] = useState<FinancialRecordType>(() => {
    const recordTypeField = fieldMap.get("record_type");
    const value = String(recordTypeField?.value || recordTypeField?.choices[0]?.code || "expense") as FinancialRecordType;
    return value in financialRecordSections ? value : "expense";
  });
  const recordSections = financialRecordSections[recordType];
  const activeFinancialFields = new Set([
    ...recordSections.essentials,
    ...recordSections.payment,
    ...recordSections.accounting,
    ...recordSections.scheduling,
    "notes",
  ]);

  function fieldLabel(field: CompanyField) {
    const copy = isFinancialRecord ? financialRecordFieldCopy[recordType][field.name] : undefined;
    return copy ? t(copy[0], copy[1]) : field.label;
  }

  function fieldHelpText(field: CompanyField) {
    if (!isFinancialRecord) {
      return field.helpText;
    }
    if (field.name === "amount_without_vat" && recordType === "payroll") {
      return t(
        "company_record_payroll_gross_help",
        "Valor bruto antes da retenção de IRS. A Segurança Social é calculada no módulo de remunerações.",
      );
    }
    if (field.name === "withholding_rate" && recordType === "income") {
      return t(
        "company_record_income_withholding_help",
        "Só preenche se o cliente tiver efetuado retenção na fonte; essa retenção é crédito da empresa.",
      );
    }
    if (field.name === "withholding_rate" && recordType === "expense") {
      return t(
        "company_record_expense_withholding_help",
        "Usa apenas quando a empresa retém imposto ao fornecedor e o entrega à Autoridade Tributária.",
      );
    }
    if (field.name === "category" && recordType === "income") {
      return t(
        "company_record_income_category_help",
        "Indica a natureza da receita, por exemplo vendas, prestação de serviços ou rendimentos financeiros.",
      );
    }
    if (field.name === "category" && recordType === "payroll") {
      return t("company_record_payroll_category_help", "Usa salário, subsídio de férias, subsídio de Natal ou outro.");
    }
    return field.helpText;
  }

  useEffect(() => {
    const form = formRef.current;
    if (!form || !isFinancialRecord) {
      return;
    }
    const amountInput = form.elements.namedItem("amount_without_vat") as HTMLInputElement | null;
    const vatRateInput = form.elements.namedItem("vat_rate") as HTMLInputElement | HTMLSelectElement | null;
    const withholdingRateInput = form.elements.namedItem("withholding_rate") as HTMLInputElement | HTMLSelectElement | null;
    const vatAmountInput = form.elements.namedItem("vat_amount") as HTMLInputElement | null;
    const withholdingAmountInput = form.elements.namedItem("withholding_amount") as HTMLInputElement | null;
    const totalAmountInput = form.elements.namedItem("total_amount") as HTMLInputElement | null;
    const serviceKindInput = form.elements.namedItem("service_kind") as HTMLInputElement | HTMLSelectElement | null;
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
      if (["payroll", "tax", "transfer"].includes(recordType)) {
        vatRate = 0;
      } else if (serviceKindInput?.value === "medical_act") {
        vatRate = 0;
        if ("options" in vatRateInput && [...vatRateInput.options].some((option) => option.value === "0.00")) {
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
  }, [isFinancialRecord, fields, recordType]);

  function renderField(field: CompanyField, wide = false) {
    const error = fieldError(state, field.name);
    const label = fieldLabel(field);
    const helpText = fieldHelpText(field);
    const common = (
      <>
        <span className="flex min-h-[1.25rem] max-w-full items-start gap-1.5 text-sm font-medium leading-snug text-slate-700">
          <span className="min-w-0 break-words">{label}</span>
          {helpText ? (
            <HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true">
              <title>{helpText}</title>
            </HelpCircle>
          ) : null}
        </span>
        <span className="block min-h-[1.25rem] text-xs leading-snug text-slate-500">{helpText}</span>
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
          <select
            name={field.name}
            defaultValue={fieldValue(field)}
            required={field.required}
            className={selectClass}
            onChange={field.name === "record_type" ? (event) => setRecordType(event.target.value as FinancialRecordType) : undefined}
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
          <input
            name={field.name}
            type="checkbox"
            defaultChecked={field.value === true || field.value === "true"}
            className="h-4 w-4 shrink-0"
          />
          <span className="min-w-0 break-words">{label}</span>
          {helpText ? (
            <HelpCircle className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true">
              <title>{helpText}</title>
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
          placeholder={
            isFinancialRecord && field.name === "category"
              ? recordType === "income"
                ? t("company_record_income_category_placeholder", "Ex.: prestação de serviços")
                : recordType === "payroll"
                  ? t("company_record_payroll_category_placeholder", "Ex.: salário")
                  : recordType === "tax"
                    ? t("company_record_tax_category_placeholder", "Ex.: IVA, IRS ou Segurança Social")
                    : undefined
              : undefined
          }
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

  function renderPreservedFinancialFields() {
    if (!isFinancialRecord) {
      return null;
    }
    return fields
      .filter((field) => !activeFinancialFields.has(field.name) && field.type !== "file")
      .map((field) => {
        const value = fieldValue(field);
        if (Array.isArray(value)) {
          return value.map((item) => (
            <input key={`${field.name}-${item}`} type="hidden" name={`${field.name}[]`} value={item} />
          ));
        }
        if (field.type === "checkbox") {
          return (
            <input
              key={field.name}
              type="hidden"
              name={field.name}
              value={field.value === true || field.value === "true" ? "true" : "false"}
            />
          );
        }
        return <input key={field.name} type="hidden" name={field.name} value={value} />;
      });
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
      {renderPreservedFinancialFields()}
      {isFinancialRecord ? (
        <>
          {renderSection(
            t("company_form_section_essentials", "Essentials"),
            recordType === "income"
              ? t("company_form_income_essentials_desc", "Record the customer, invoice, taxable base, VAT and expected receipt.")
              : recordType === "expense"
                ? t("company_form_expense_essentials_desc", "Record the supplier, expense nature, invoice base, VAT and payment.")
                : recordType === "payroll"
                  ? t("company_form_payroll_essentials_desc", "Record gross remuneration and IRS withheld. Use the payroll calculator for Social Security and the full employer cost.")
                  : recordType === "tax"
                    ? t("company_form_tax_essentials_desc", "Record the tax or contribution, its fiscal entity, due date and amount payable.")
                    : t("company_form_transfer_essentials_desc", "Record an internal account transfer. VAT and withholding do not apply."),
            recordSections.essentials,
            { primary: true, wideNames: ["description"] },
          )}
          {renderSection(
            t("company_form_section_payment", "Payment and document"),
            recordType === "income"
              ? t("company_form_income_payment_desc", "Track whether the invoice is issued, due, received and which account received it.")
              : recordType === "payroll"
                ? t("company_form_payroll_payment_desc", "Track the salary payment and attach the payslip or payment proof when available.")
                : recordType === "tax"
                  ? t("company_form_tax_payment_desc", "Track the payment to the public entity and keep the declaration or proof attached.")
                  : t("company_form_section_payment_desc", "Attach payment status, bank account, document, invoice number, and settlement dates."),
            recordSections.payment,
          )}
          {renderSection(
            t("company_form_section_accounting", "Accounting details"),
            recordType === "payroll"
              ? t("company_form_payroll_accounting_desc", "IRS withheld is retained from the worker. Social Security and employer charges belong to the payroll calculation.")
              : recordType === "tax" || recordType === "transfer"
                ? t("company_form_tax_accounting_desc", "Keep the cost centre and accounting review state without applying VAT to this movement.")
                : t("company_form_section_accounting_desc", "Keep VAT, withholding, cost center, service kind, and accounting status aligned."),
            recordSections.accounting,
          )}
          {recordSections.scheduling.length > 0
            ? renderSection(
                t("company_form_section_scheduling", "Scheduling"),
                recordType === "income"
                  ? t("company_form_income_scheduling_desc", "Use for recurring invoices or predictable receipts.")
                  : t("company_form_section_scheduling_desc", "Turn this record into a scheduled or recurring movement when needed."),
                recordSections.scheduling,
              )
            : null}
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
