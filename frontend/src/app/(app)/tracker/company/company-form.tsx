"use client";

import Link from "next/link";
import { startTransition, useActionState, useEffect, useRef, useState } from "react";
import { HelpCircle, Plus, Save, X } from "lucide-react";
import { CompanyInvoiceDocumentUpload, type ParsedInvoiceQr } from "./company-invoice-document-upload";
import {
  createCompanyCounterpartyQuickAction,
  type CompanyCounterpartyQuickActionState,
} from "@/app/(app)/tracker/company/company-actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { CompanyField, CompanyMissingDocumentRecord } from "@/types/xpense";

type CompanyFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  fields: CompanyField[];
  submitLabel: string;
  cancelHref: string;
  translations?: TranslationMap;
  preserveQrAmounts?: boolean;
  companyNipc?: string;
  canManageDocuments?: boolean;
  hiddenFields?: Record<string, string>;
  documentRecords?: CompanyMissingDocumentRecord[];
  movementOnly?: boolean;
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
  "service_kind_options",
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
    payment: ["payment_status", "payment_date", "payment_method", "bank_account", "document", "document_upload", "invoice_number", "series"],
    accounting: ["cost_center", "service_kind", "vat_amount", "withholding_amount", "accounting_status"],
    scheduling: ["is_scheduled", "scheduled_for", "recurrence", "recurrence_until"],
  },
  expense: {
    essentials: ["record_type", "description", "category_rule", "category", "counterparty", "issue_date", "amount_without_vat", "vat_rate", "total_amount", "payer", "payment_status"],
    payment: ["payment_date", "due_date", "payment_method", "document", "document_upload", "invoice_number", "series"],
    accounting: ["project", "cost_center", "service_kind", "withholding_rate", "vat_amount", "withholding_amount", "accounting_status"],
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
    vat_amount: ["company_record_income_vat_amount", "IVA liquidado (€)"],
    withholding_rate: ["company_record_income_withholding_rate", "Retenção sofrida (%)"],
    withholding_amount: ["company_record_income_withholding_amount", "Retenção sofrida (€)"],
    total_amount: ["company_record_income_total", "Total da receita"],
    payment_status: ["company_record_income_payment_status", "Estado de recebimento"],
    payment_date: ["company_record_income_payment_date", "Data de recebimento"],
    payment_method: ["company_record_income_payment_method", "Método de recebimento"],
    bank_account: ["company_record_income_bank_account", "Conta de recebimento"],
    document: ["company_record_income_document", "Fatura / documento"],
  },
  expense: {
    counterparty: ["company_record_expense_counterparty", "Fornecedor / entidade"],
    counterparty_tax_id: ["company_record_counterparty_tax_id", "NIF / VAT / NIPC"],
    category: ["company_record_expense_category", "Natureza da despesa"],
    amount_without_vat: ["company_record_expense_base", "Valor da despesa sem IVA"],
    vat_amount: ["company_record_expense_vat_amount", "IVA dedutível (€)"],
    withholding_rate: ["company_record_expense_withholding_rate", "Retenção na fonte (%)"],
    withholding_amount: ["company_record_expense_withholding_amount", "Retenção a entregar (€)"],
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
    withholding_amount: ["company_record_payroll_withholding_amount", "IRS retido (€)"],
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

function scalarFieldValue(field?: CompanyField) {
  if (!field) {
    return "";
  }
  const value = fieldValue(field);
  return Array.isArray(value) ? String(value[0] || "") : value;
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

export function CompanyForm({ action, fields, submitLabel, cancelHref, translations, preserveQrAmounts, companyNipc = "", canManageDocuments = false, hiddenFields, documentRecords = [], movementOnly = false }: CompanyFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const initialQuickCounterpartyState: CompanyCounterpartyQuickActionState = {
    ...initialMutationState,
  };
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
  const counterpartyField = fieldMap.get("counterparty");
  const counterpartyTaxIdFieldName = isFinancialRecord ? "counterparty_tax_id" : "extracted_supplier_nif";
  const canCreateCounterparty = (isFinancialRecord || isDocument) && Boolean(counterpartyField);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [recordType, setRecordType] = useState<FinancialRecordType>(() => {
    const recordTypeField = fieldMap.get("record_type");
    const value = String(recordTypeField?.value || recordTypeField?.choices[0]?.code || "expense") as FinancialRecordType;
    return value in financialRecordSections ? value : "expense";
  });
  const [employeePayBasis, setEmployeePayBasis] = useState(
    () => scalarFieldValue(fieldMap.get("pay_basis")) || "monthly",
  );
  const [counterpartyChoices, setCounterpartyChoices] = useState(
    () => counterpartyField?.choices || [],
  );
  const [selectedCounterparty, setSelectedCounterparty] = useState(() =>
    scalarFieldValue(counterpartyField),
  );
  const [counterpartyTaxId, setCounterpartyTaxId] = useState(() => scalarFieldValue(fieldMap.get(counterpartyTaxIdFieldName)));
  const [counterpartyInput, setCounterpartyInput] = useState(() => {
    const selected = counterpartyField?.choices.find((choice) => choice.code === scalarFieldValue(counterpartyField));
    return selected?.label || scalarFieldValue(fieldMap.get(counterpartyTaxIdFieldName));
  });
  const [counterpartyModalOpen, setCounterpartyModalOpen] = useState(false);
  const [invoicePrefill, setInvoicePrefill] = useState<Record<string, string> | null>(null);
  const [invoiceRateChoices, setInvoiceRateChoices] = useState<Record<string, string>>({});
  const [documentRecordId, setDocumentRecordId] = useState(() => scalarFieldValue(fieldMap.get("link_record_id")));
  const [documentTotal, setDocumentTotal] = useState(() => scalarFieldValue(fieldMap.get("extracted_total")));
  const [documentBase, setDocumentBase] = useState(() => scalarFieldValue(fieldMap.get("extracted_base_amount")));
  const [documentVat, setDocumentVat] = useState(() => scalarFieldValue(fieldMap.get("extracted_vat_amount")));
  const [documentResolution, setDocumentResolution] = useState("");
  const [documentDiscrepancyNote, setDocumentDiscrepancyNote] = useState("");
  const [payer, setPayer] = useState(() => {
    const employee = scalarFieldValue(fieldMap.get("payer_employee"));
    const account = scalarFieldValue(fieldMap.get("bank_account"));
    return employee ? `employee:${employee}` : account ? `account:${account}` : "";
  });
  const [category, setCategory] = useState(() => scalarFieldValue(fieldMap.get("category")));
  const [quickCounterpartyState, quickCounterpartyAction, quickCounterpartyPending] = useActionState(
    createCompanyCounterpartyQuickAction,
    initialQuickCounterpartyState,
  );
  const configuredRecordSections = financialRecordSections[recordType];
  const recordSections = movementOnly
    ? {
        ...configuredRecordSections,
        essentials: configuredRecordSections.essentials.filter((name) => !["payer", "payment_status"].includes(name)),
        payment: [],
      }
    : configuredRecordSections;
  const activeFinancialFields = new Set([
    ...recordSections.essentials,
    ...recordSections.payment,
    ...recordSections.accounting,
    ...recordSections.scheduling,
    "notes",
    ...(recordSections.essentials.includes("counterparty") ? ["counterparty_tax_id"] : []),
    ...(!movementOnly && recordType === "expense" ? ["bank_account", "payer_employee"] : []),
  ]);

  function fieldLabel(field: CompanyField) {
    if (isDocument && field.name === "counterparty") {
      return t("company_document_entity", "Entidade / fornecedor");
    }
    const copy = isFinancialRecord ? financialRecordFieldCopy[recordType][field.name] : undefined;
    return copy ? t(copy[0], copy[1]) : field.label;
  }

  function fieldHelpText(field: CompanyField) {
    if (isDocument && field.name === "counterparty") {
      return t("company_document_entity_help", "Selecione uma entidade existente ou introduza o NIF, VAT ou NIPC.");
    }
    if (isDocument && (field.name === "file" || field.name === "source_url")) {
      return t("company_document_attachment_help", "Preencha pelo menos o ficheiro ou o link do documento.");
    }
    if (!isFinancialRecord) {
      return field.helpText;
    }
    if (field.name === "bank_account" && recordType === "expense") {
      return t("company_expense_bank_balance_help", "A paid expense reduces the selected company account balance.");
    }
    if (field.name === "counterparty_tax_id" && recordType === "expense") {
      return t("company_record_counterparty_tax_id_help", "Indica o NIF, VAT ou NIPC sem criar uma entidade.");
    }
    if (field.name === "amount_without_vat" && recordType === "payroll") {
      return t(
        "company_record_payroll_gross_help",
        "Valor bruto antes da retenção de IRS. A Segurança Social é calculada no módulo de remunerações.",
      );
    }
    if (field.name === "vat_rate") {
      return t(
        "company_record_vat_rate_help",
        "Taxa de IVA aplicada à base tributável. Escolhe 0% quando a operação é isenta ou não sujeita.",
      );
    }
    if (field.name === "vat_amount") {
      return t(
        recordType === "expense" ? "company_record_expense_vat_amount_help" : "company_record_vat_amount_help",
        recordType === "expense"
          ? "Valor do IVA calculado sobre a base. Pode ser dedutível conforme o enquadramento da despesa."
          : "Valor do IVA calculado sobre a base tributável.",
      );
    }
    if (field.name === "withholding_amount") {
      return t(
        recordType === "expense" ? "company_record_expense_withholding_amount_help" : "company_record_withholding_amount_help",
        recordType === "expense"
          ? "Valor retido ao fornecedor e a entregar à Autoridade Tributária; reduz o valor pago ao fornecedor."
          : "Valor de retenção calculado sobre a base tributável.",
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
      if (preserveQrAmounts
        && amount === parseDecimal(scalarFieldValue(fieldMap.get("amount_without_vat")))
        && vatRate === parseDecimal(scalarFieldValue(fieldMap.get("vat_rate")))
        && withholdingRate === parseDecimal(scalarFieldValue(fieldMap.get("withholding_rate")))
        && recordType === scalarFieldValue(fieldMap.get("record_type"))) {
        vatAmountInput.value = scalarFieldValue(fieldMap.get("vat_amount"));
        withholdingAmountInput.value = scalarFieldValue(fieldMap.get("withholding_amount"));
        totalAmountInput.value = scalarFieldValue(fieldMap.get("total_amount"));
        return;
      }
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
  }, [isFinancialRecord, fields, recordType, preserveQrAmounts]);

  useEffect(() => {
    const createdCounterparty = quickCounterpartyState.createdCounterparty;
    if (!createdCounterparty) {
      return;
    }
    startTransition(() => {
      setCounterpartyChoices((choices) =>
        choices.some((choice) => choice.code === String(createdCounterparty.id))
          ? choices
          : [...choices, { code: String(createdCounterparty.id), label: createdCounterparty.title }],
      );
      setSelectedCounterparty(String(createdCounterparty.id));
      setCounterpartyInput(createdCounterparty.title);
      setCounterpartyTaxId("");
      setCounterpartyModalOpen(false);
    });
  }, [quickCounterpartyState.createdCounterparty]);

  useEffect(() => {
    const form = formRef.current;
    if (!form || !invoicePrefill) return;
    for (const [name, value] of Object.entries(invoicePrefill)) {
      const control = form.elements.namedItem(name);
      if (control instanceof HTMLInputElement || control instanceof HTMLSelectElement || control instanceof HTMLTextAreaElement) {
        control.value = value;
        control.dispatchEvent(new Event("input", { bubbles: true }));
        control.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
    for (const [name, value] of Object.entries({
      vat_amount: invoicePrefill.vat_amount,
      withholding_amount: invoicePrefill.withholding_amount,
      total_amount: invoicePrefill.total_amount,
    })) {
      const input = form.elements.namedItem(name);
      if (input instanceof HTMLInputElement && value) input.value = value;
    }
    setInvoicePrefill(null);
  }, [invoicePrefill, recordType]);

  function applyInvoiceQr(invoice: ParsedInvoiceQr) {
    const normalizeTaxId = (value: string) => value.replace(/\s+/g, "").toUpperCase().replace(/^PT/, "");
    const issued = Boolean(companyNipc && normalizeTaxId(invoice.issuerNif) === normalizeTaxId(companyNipc));
    const nextRecordType: FinancialRecordType = issued ? "income" : "expense";
    const taxId = issued ? invoice.buyerNif : invoice.issuerNif;
    const vatRate = invoice.baseAmount > 0 ? (invoice.vatAmount / invoice.baseAmount) * 100 : 0;
    const withholdingRate = invoice.baseAmount > 0 ? (invoice.withholdingAmount / invoice.baseAmount) * 100 : 0;
    const invoiceNumber = invoice.invoiceNumber;
    setRecordType(nextRecordType);
    setCounterpartyInput(taxId);
    setCounterpartyTaxId(taxId);
    setSelectedCounterparty("");
    setCategory(issued ? t("company_qr_category_issued_invoice", "Fatura emitida") : t("company_qr_category_received_invoice", "Fatura recebida"));
    setInvoiceRateChoices({ vat_rate: vatRate.toFixed(2), withholding_rate: withholdingRate.toFixed(2) });
    setInvoicePrefill({
      record_type: nextRecordType,
      description: `${issued ? t("company_qr_category_issued_invoice", "Fatura emitida") : t("company_qr_category_received_invoice", "Fatura recebida")} ${invoiceNumber}`.trim(),
      issue_date: invoice.issueDate,
      amount_without_vat: invoice.baseAmount.toFixed(2),
      vat_rate: vatRate.toFixed(2),
      withholding_rate: withholdingRate.toFixed(2),
      vat_amount: invoice.vatAmount.toFixed(2),
      withholding_amount: invoice.withholdingAmount.toFixed(2),
      total_amount: (invoice.totalAmount - invoice.withholdingAmount).toFixed(2),
      invoice_number: invoiceNumber,
      series: invoiceNumber.split("/", 1)[0].slice(0, 40),
      payment_status: "unpaid",
      payment_date: "",
      document: "",
      notes: [
        invoice.atcud ? `ATCUD: ${invoice.atcud}` : "",
        invoice.paymentMethodCode ? `Método de pagamento (código): ${invoice.paymentMethodCode}` : "",
        invoice.paymentIban ? `IBAN indicado: ${invoice.paymentIban}` : "",
        invoice.paymentAmount !== null ? `Valor indicado para pagamento: ${invoice.paymentAmount.toFixed(2)} €` : "",
        invoice.documentType || invoice.documentStatus ? `Tipo/estado do documento: ${[invoice.documentType, invoice.documentStatus].filter(Boolean).join("/")}` : "",
      ].filter(Boolean).join("\n"),
    });
  }

  function applyDocumentInvoiceQr(invoice: ParsedInvoiceQr) {
    const reference = invoice.invoiceNumber || invoice.atcud;
    setDocumentTotal(invoice.totalAmount.toFixed(2));
    setDocumentBase(invoice.baseAmount.toFixed(2));
    setDocumentVat(invoice.vatAmount.toFixed(2));
    setInvoicePrefill({
      title: `${t("company_document_invoice", "Fatura")} ${reference}`.trim(),
      document_type: "received_invoice",
      issue_date: invoice.issueDate,
      invoice_number: invoice.invoiceNumber,
      extracted_supplier_nif: invoice.issuerNif,
      extracted_total: invoice.totalAmount.toFixed(2),
      extracted_base_amount: invoice.baseAmount.toFixed(2),
      extracted_vat_amount: invoice.vatAmount.toFixed(2),
      extracted_withholding_amount: invoice.withholdingAmount.toFixed(2),
      notes: [
        invoice.atcud ? `ATCUD: ${invoice.atcud}` : "",
        invoice.documentType || invoice.documentStatus
          ? `Tipo/estado do documento: ${[invoice.documentType, invoice.documentStatus].filter(Boolean).join("/")}`
          : "",
      ].filter(Boolean).join("\n"),
    });
  }

  function renderField(field: CompanyField, wide = false) {
    const error = fieldError(state, field.name)
      || (canCreateCounterparty && field.name === "counterparty" ? fieldError(state, counterpartyTaxIdFieldName) : null);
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

    if (isDocument && field.name === "file") {
      return (
        <div key={field.name} className={className}>
          {common}
          <CompanyInvoiceDocumentUpload
            companyNipc={companyNipc}
            onInvoiceParsed={applyDocumentInvoiceQr}
            translations={translations}
            name={field.name}
          />
        </div>
      );
    }

    if (isFinancialRecord && field.name === "document_upload") {
      if (!canManageDocuments) return null;
      return (
        <div key={field.name} className={className}>
          {common}
          <CompanyInvoiceDocumentUpload
            companyNipc={companyNipc}
            onInvoiceParsed={applyInvoiceQr}
            translations={translations}
            name={field.name}
          />
        </div>
      );
    }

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
      const isQuickCounterpartySelect = canCreateCounterparty && field.name === "counterparty";
      const choices = isQuickCounterpartySelect ? counterpartyChoices : field.choices;
      if (isQuickCounterpartySelect) {
        const datalistId = "company-counterparty-options";
        return (
          <div key={field.name} className={className}>
            {common}
            <div className="flex min-w-0 items-stretch gap-2">
              <Input
                list={datalistId}
                value={counterpartyInput}
                onChange={(event) => {
                  const value = event.target.value;
                  const match = choices.find((choice) => choice.code && choice.label.trim().toLocaleLowerCase() === value.trim().toLocaleLowerCase());
                  setCounterpartyInput(value);
                  setSelectedCounterparty(match?.code || "");
                  setCounterpartyTaxId(match ? "" : value);
                }}
                placeholder={t("company_record_supplier_or_tax_id", "Seleciona um fornecedor ou escreve o NIF / VAT / NIPC")}
                className="min-w-0 flex-1"
                autoComplete="off"
                aria-label={label}
              />
              <datalist id={datalistId}>
                {choices.filter((choice) => choice.code).map((choice) => <option key={choice.code} value={choice.label} />)}
              </datalist>
              <input type="hidden" name="counterparty" value={selectedCounterparty} />
              <input type="hidden" name={counterpartyTaxIdFieldName} value={counterpartyTaxId} />
              <Button
                type="button"
                variant="secondary"
                className="h-11 shrink-0 px-3"
                onClick={() => setCounterpartyModalOpen(true)}
                title={t("company_new_counterparty", "Novo fornecedor ou entidade")}
                aria-label={t("company_new_counterparty", "Novo fornecedor ou entidade")}
              >
                <Plus className="h-4 w-4" />
                <span className="hidden sm:inline">{t("company_new_counterparty_short", "Novo")}</span>
              </Button>
            </div>
          </div>
        );
      }
      const importedRate = invoiceRateChoices[field.name];
      const choicesWithInvoiceRate = importedRate && !choices.some((choice) => choice.code === importedRate)
        ? [...choices, { code: importedRate, label: `${Number(importedRate)}% · fatura` }]
        : choices;
      const select = (
        <select
          name={field.name}
          value={isQuickCounterpartySelect ? selectedCounterparty : undefined}
          defaultValue={isQuickCounterpartySelect ? undefined : fieldValue(field)}
          required={field.required}
          className={isQuickCounterpartySelect ? `${selectClass} flex-1` : selectClass}
          onChange={(event) => {
            if (field.name === "access_role" && formRef.current) {
              const defaults = field.choices.find((choice) => choice.code === event.target.value)?.defaults;
              if (defaults) {
                for (const [name, value] of Object.entries(defaults)) {
                  const input = formRef.current.elements.namedItem(name);
                  if (input instanceof HTMLInputElement && input.type === "checkbox") {
                    input.checked = value === "true";
                  }
                }
              }
            }
            if (field.name === "record_type") {
              setRecordType(event.target.value as FinancialRecordType);
            }
            if (field.name === "link_record_id") {
              setDocumentRecordId(event.target.value);
              setDocumentResolution("");
            }
            if (field.name === "pay_basis") {
              setEmployeePayBasis(event.target.value);
            }
            if (isQuickCounterpartySelect) {
              setSelectedCounterparty(event.target.value);
            }
            if (field.name === "category_rule") {
              const defaults = field.choices.find((choice) => choice.code === event.target.value)?.defaults;
              if (defaults && formRef.current) {
                for (const [name, value] of Object.entries(defaults)) {
                  if (!value) continue;
                  if (name === "category") {
                    setCategory(value);
                  } else if (name === "counterparty") {
                    setSelectedCounterparty(value);
                    const matchedCounterparty = counterpartyChoices.find((choice) => choice.code === value);
                    setCounterpartyInput(matchedCounterparty?.label || "");
                    setCounterpartyTaxId("");
                  } else {
                    const input = formRef.current.elements.namedItem(name);
                    if (input instanceof HTMLInputElement || input instanceof HTMLSelectElement || input instanceof HTMLTextAreaElement) {
                      input.value = value;
                      input.dispatchEvent(new Event("change", { bubbles: true }));
                    }
                  }
                }
              }
            }
            if (field.name === "payer_employee" && event.target.value && formRef.current) {
              const status = formRef.current.elements.namedItem("payment_status") as HTMLSelectElement | null;
              const account = formRef.current.elements.namedItem("bank_account") as HTMLSelectElement | null;
              if (status) status.value = "paid";
              if (account) account.value = "";
            }
          }}
        >
          {choicesWithInvoiceRate.map((choice) => (
            <option key={`${field.name}-${choice.code}`} value={choice.code}>
              {choice.label}
            </option>
          ))}
        </select>
      );
      return (
        <label key={field.name} className={className}>
          {common}
          {select}
          {field.name === "category_rule" && recordType === "expense" ? (
            <span className="block text-xs leading-snug text-slate-500">
              {t("company_category_rule_configure_help", "Crie e altere regras em Configuração > Regras de despesas.")} {" "}
              <Link href="/tracker/company/expense-rules/add/" className="font-medium text-emerald-700 underline underline-offset-2">
                {t("company_category_rule_configure_link", "Configurar regras")}
              </Link>
            </span>
          ) : null}
          {["cost_center", "default_cost_center"].includes(field.name) ? (
            <Link href="/tracker/company/cost-centers/" className="block text-xs font-medium text-emerald-700 underline underline-offset-2">
              {t("company_manage_cost_centers", "Manage cost centers")}
            </Link>
          ) : null}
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
    const moneyField = ["amount_without_vat", "vat_amount", "withholding_amount", "total_amount"].includes(field.name);
    return (
      <label key={field.name} className={className}>
        {common}
        <div className={moneyField ? "relative" : undefined}>
          <Input
            className={moneyField ? "min-w-0 pr-10" : "min-w-0"}
            name={field.name}
            type={field.type === "number" ? "number" : field.type === "date" ? "date" : field.type === "url" ? "url" : "text"}
            step={field.type === "number" ? (field.name === "hourly_rate_override" ? "0.0001" : "0.01") : undefined}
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
            value={isFinancialRecord && recordType === "expense" && field.name === "category" ? category : undefined}
            defaultValue={isFinancialRecord && recordType === "expense" && field.name === "category" ? undefined : fieldValue(field)}
            onChange={
              isFinancialRecord && recordType === "expense" && field.name === "category"
                ? (event) => setCategory(event.target.value)
                : isDocument && field.name === "extracted_total"
                  ? (event) => {
                      setDocumentTotal(event.target.value);
                      setDocumentResolution("");
                    }
                : isDocument && field.name === "extracted_base_amount"
                  ? (event) => {
                      setDocumentBase(event.target.value);
                      setDocumentResolution("");
                    }
                : isDocument && field.name === "extracted_vat_amount"
                  ? (event) => {
                      setDocumentVat(event.target.value);
                      setDocumentResolution("");
                    }
                  : undefined
            }
            required={field.required}
            readOnly={calculated}
          />
          {moneyField ? (
            <span className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-slate-500">
              €
            </span>
          ) : null}
        </div>
      </label>
    );
  }

  function renderFields(names: string[], wideNames: string[] = []) {
    return names.map((name) => {
      if (name === "payer") {
        const accounts = fieldMap.get("bank_account")?.choices || [];
        const employees = fieldMap.get("payer_employee")?.choices || [];
        return (
          <label key="payer" className="min-w-0 space-y-1.5">
            <span className="text-sm font-medium text-slate-700">{t("company_qr_payer", "Who paid?")}</span>
            <select className={selectClass} value={payer} onChange={(event) => setPayer(event.target.value)}>
              <option value="">{t("company_qr_payer_unknown", "Not specified")}</option>
              <optgroup label={t("company_qr_company_account", "Company account")}>
                {accounts.filter((choice) => choice.code).map((choice) => <option key={choice.code} value={`account:${choice.code}`}>{choice.label}</option>)}
              </optgroup>
              <optgroup label={t("company_qr_employee", "Employee paid personally")}>
                {employees.filter((choice) => choice.code).map((choice) => <option key={choice.code} value={`employee:${choice.code}`}>{choice.label}</option>)}
              </optgroup>
            </select>
            <input type="hidden" name="bank_account" value={payer.startsWith("account:") ? payer.slice(8) : ""} />
            <input type="hidden" name="payer_employee" value={payer.startsWith("employee:") ? payer.slice(9) : ""} />
            <span className="block text-xs text-slate-500">{t("company_expense_bank_balance_help", "A paid expense reduces the selected company account balance.")}</span>
            {fieldError(state, "bank_account") || fieldError(state, "payer_employee") ? (
              <span className="block text-xs text-rose-600">{fieldError(state, "bank_account") || fieldError(state, "payer_employee")}</span>
            ) : null}
          </label>
        );
      }
      const field = fieldMap.get(name);
      return field ? renderField(field, wideNames.includes(name)) : null;
    });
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

  const selectedDocumentRecord = documentRecords.find((record) => String(record.id) === documentRecordId);
  const derivedDocumentTotal = documentTotal.trim()
    || (documentBase.trim() ? (Number(documentBase.replace(",", ".")) + Number(documentVat.replace(",", ".") || 0)).toFixed(2) : "");
  const parsedDocumentTotal = Number(String(derivedDocumentTotal || "").replace(",", "."));
  const movementGrossAmount = selectedDocumentRecord
    ? Number(selectedDocumentRecord.totalAmount) + Number(selectedDocumentRecord.withholdingAmount)
    : 0;
  const documentAmountConflict = Boolean(
    selectedDocumentRecord
    && Number.isFinite(parsedDocumentTotal)
    && parsedDocumentTotal >= 0
    && derivedDocumentTotal
    && Math.abs(parsedDocumentTotal - movementGrossAmount) >= 0.005,
  );

    return (
      <>
        <form ref={formRef} action={formAction} className="space-y-5">
      {Object.entries(hiddenFields || {}).map(([name, value]) => <input key={name} type="hidden" name={name} value={value} />)}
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
          {recordSections.payment.length ? renderSection(
            t("company_form_section_payment", "Payment and document"),
            t("company_form_section_payment_desc", "Attach payment status, bank account, document, invoice number, and settlement dates."),
            recordSections.payment,
          ) : null}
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
            [
              "link_record_id",
              "title",
              "file",
              "source_url",
              "document_type",
              "counterparty",
              "issue_date",
              "extracted_base_amount",
              "extracted_vat_amount",
              "extracted_withholding_amount",
              "extracted_total",
            ],
            { primary: true, wideNames: ["title"] },
          )}
          {documentAmountConflict && selectedDocumentRecord ? (
            <section className="space-y-3 rounded-md border border-amber-200 bg-amber-50 p-4 text-sm">
              <p className="font-medium text-amber-900">
                {t(
                  "company_document_amount_conflict",
                  `O movimento tem ${movementGrossAmount.toFixed(2)} € e a fatura ${parsedDocumentTotal.toFixed(2)} €. Como quer resolver?`,
                )}
              </p>
              <label className="flex gap-2 text-slate-700">
                <input
                  type="radio"
                  name="document_amount_resolution"
                  value="replace"
                  checked={documentResolution === "replace"}
                  onChange={() => setDocumentResolution("replace")}
                  required
                />
                <span>{t("company_document_amount_use_document", "Substituir os valores do movimento pelos valores da fatura")}</span>
              </label>
              <label className="flex gap-2 text-slate-700">
                <input
                  type="radio"
                  name="document_amount_resolution"
                  value="keep"
                  checked={documentResolution === "keep"}
                  onChange={() => setDocumentResolution("keep")}
                  required
                />
                <span>{t("company_document_amount_keep_movement", "Manter o valor do movimento")}</span>
              </label>
              {documentResolution === "keep" ? (
                <label className="block space-y-1.5">
                  <span className="font-medium text-amber-900">{t("company_document_discrepancy_note", "Nota explicativa")}</span>
                  <textarea
                    name="document_discrepancy_note"
                    value={documentDiscrepancyNote}
                    onChange={(event) => setDocumentDiscrepancyNote(event.target.value)}
                    rows={3}
                    required
                    className="w-full rounded-md border border-amber-300 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
                  />
                </label>
              ) : null}
            </section>
          ) : null}
          {renderSection(
            t("company_form_section_archive", "Archive and accounting"),
            t("company_form_section_archive_desc", "Classify workspace, period, status, tags, supplier NIF, and notes."),
            ["category", "period_month", "invoice_number", "workspace", "tags", "status", "accounting_status", "notes"],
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
            t("company_form_section_employee_contract_desc", "Defina salário ou preço por hora, horário contratual e descontos."),
            [
              "contract_type",
              "pay_basis",
              ...(employeePayBasis === "hourly" ? ["hourly_rate_override"] : ["default_gross_salary"]),
              "contractual_daily_hours",
              "contractual_weekly_hours",
              "subject_to_social_security",
              "employee_social_security_rate",
              "employer_social_security_rate",
              "is_active",
            ],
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
            ["default_description", "default_category", "default_counterparty", "default_project", "default_service_kind", "default_cost_center", "default_vat_treatment", "default_vat_rate", "default_withholding_rate", "default_amount", "default_payment_method", "requires_document"],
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
        <Button disabled={pending || Boolean(documentAmountConflict && (!documentResolution || (documentResolution === "keep" && !documentDiscrepancyNote.trim())))}>
          <Save className="h-4 w-4" />
          {pending ? t("saving", "Saving") : submitLabel}
        </Button>
        <Button asChild variant="secondary">
          <Link href={cancelHref}>{t("cancel", "Cancel")}</Link>
        </Button>
      </div>
        </form>
        {canCreateCounterparty && counterpartyModalOpen ? (
          <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/30 p-4 sm:items-center">
            <div
              role="dialog"
              aria-modal="true"
              aria-labelledby="company-counterparty-dialog-title"
              className="w-full max-w-xl rounded-lg border border-slate-200 bg-white p-5 shadow-xl"
            >
              <div className="mb-4 flex items-start justify-between gap-4">
                <div>
                  <h2 id="company-counterparty-dialog-title" className="text-lg font-semibold text-slate-950">
                    {t("company_new_counterparty", "Novo fornecedor ou entidade")}
                  </h2>
                  <p className="mt-1 text-sm text-slate-500">
                    {t(
                      "company_new_counterparty_help",
                      "Crie a entidade sem sair do movimento. Se veio de um QR fiscal, confirme o NIF do emissor.",
                    )}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setCounterpartyModalOpen(false)}
                  className="rounded-md p-1.5 text-slate-500 transition hover:bg-slate-100 hover:text-slate-950"
                  title={t("close", "Fechar")}
                  aria-label={t("close", "Fechar")}
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
              {quickCounterpartyState.status === "error" ? (
                <div className="mb-4 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
                  {quickCounterpartyState.message}
                </div>
              ) : null}
              <form action={quickCounterpartyAction} className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="min-w-0 space-y-1.5">
                    <span className="text-sm font-medium text-slate-700">
                      {t("company_counterparty_kind", "Tipo")}
                    </span>
                    <select name="kind" defaultValue="supplier" className={selectClass}>
                      <option value="supplier">{t("company_counterparty_supplier", "Fornecedor")}</option>
                      <option value="customer">{t("company_counterparty_customer", "Cliente")}</option>
                      <option value="both">{t("company_counterparty_both", "Cliente e fornecedor")}</option>
                      <option value="public_entity">{t("company_counterparty_public_entity", "Entidade pública")}</option>
                    </select>
                  </label>
                  <label className="min-w-0 space-y-1.5">
                    <span className="text-sm font-medium text-slate-700">
                      {t("company_counterparty_name", "Nome")}
                    </span>
                    <Input name="name" required autoFocus />
                    <span className="text-xs text-rose-600">{fieldError(quickCounterpartyState, "name")}</span>
                  </label>
                  <label className="min-w-0 space-y-1.5">
                    <span className="text-sm font-medium text-slate-700">
                      {t("company_counterparty_nif", "NIF")}
                    </span>
                    <Input name="nif" inputMode="numeric" />
                    <span className="text-xs text-rose-600">{fieldError(quickCounterpartyState, "nif")}</span>
                  </label>
                  <label className="min-w-0 space-y-1.5">
                    <span className="text-sm font-medium text-slate-700">
                      {t("company_counterparty_email", "Email")}
                    </span>
                    <Input name="email" type="email" />
                    <span className="text-xs text-rose-600">{fieldError(quickCounterpartyState, "email")}</span>
                  </label>
                  <label className="min-w-0 space-y-1.5 sm:col-span-2">
                    <span className="text-sm font-medium text-slate-700">
                      {t("company_counterparty_contact", "Contacto")}
                    </span>
                    <Input name="contact" />
                  </label>
                  <label className="min-w-0 space-y-1.5 sm:col-span-2">
                    <span className="text-sm font-medium text-slate-700">
                      {t("company_counterparty_address", "Morada")}
                    </span>
                    <textarea name="address" rows={2} className="min-h-20 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100" />
                  </label>
                </div>
                <div className="flex flex-wrap justify-end gap-2">
                  <Button type="button" variant="secondary" onClick={() => setCounterpartyModalOpen(false)}>
                    {t("cancel", "Cancelar")}
                  </Button>
                  <Button type="submit" disabled={quickCounterpartyPending}>
                    <Save className="h-4 w-4" />
                    {quickCounterpartyPending
                      ? t("saving", "A guardar")
                      : t("company_create_counterparty", "Criar entidade")}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        ) : null}
      </>
    );
}
