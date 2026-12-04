"use client";

import { useActionState, useState } from "react";
import Link from "next/link";
import { Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { AllocationService, EditableService, ReceiptService, Service, ServiceOptions } from "./page";
import { ProcedureInput } from "./procedure-input";

type Action = (state: MutationState, data: FormData) => Promise<MutationState>;
const selectClass = "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

export function ServiceEditor({ action, service, counterparties, employees, procedureSuggestions, translations, today, redirectTo }: {
  action: Action;
  service?: EditableService;
  counterparties: ServiceOptions["counterparties"];
  employees: ServiceOptions["employees"];
  procedureSuggestions: readonly string[];
  translations: TranslationMap;
  today: string;
  redirectTo?: string;
}) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [rows, setRows] = useState(() => service?.procedures.map((p) => ({
    key: `saved-${p.id}`, id: p.id, description: p.description, expected: p.expected, patientReference: p.patientReference,
  })) || [{ key: "new-0", id: 0, description: "", expected: null, patientReference: "" }]);
  const [nextKey, setNextKey] = useState(1);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  return <form action={formAction} className="mt-4 space-y-3">
    {redirectTo ? <input type="hidden" name="next" value={redirectTo} /> : null}
    {state.status === "error" ? <p role="alert" className="rounded bg-rose-50 p-3 text-sm text-rose-700">{state.message}</p> : null}
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="space-y-1 text-sm">{t("company_service_entity", "Entity")}
        <select className={selectClass} name="counterparty" defaultValue={service?.counterpartyId || ""} required>
          <option value="">{t("company_service_select", "Select")}</option>
          {counterparties.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </label>
      <label className="space-y-1 text-sm">{t("company_service_date", "Service date")}
        <Input type="date" name="service_date" defaultValue={service?.date || today} required />
      </label>
      <label className="space-y-1 text-sm">{t("company_service_employee", "Employee who performed the service")}
        <select className={selectClass} name="employee" defaultValue={service?.employeeId || ""} required={employees.length > 0}>
          <option value="">{t("company_service_employee_unassigned", "Not specified")}</option>
          {employees.map((employee) => <option key={employee.id} value={employee.id}>{employee.name}</option>)}
        </select>
      </label>
    </div>
    <p className="text-sm font-medium">{t("company_service_procedures", "Procedures")}</p>
    {rows.map((row) => <div key={row.key} className="grid gap-2 sm:grid-cols-[1fr_1fr_10rem_auto]">
      <input type="hidden" name="procedure_id" value={row.id || ""} />
      <Input name="patient_reference" defaultValue={row.patientReference} maxLength={120} placeholder={t("company_service_patient_reference", "Patient reference (optional)")} aria-label={t("company_service_patient_reference", "Patient reference (optional)")} />
      <ProcedureInput initial={row.description} additionalOptions={procedureSuggestions} translations={translations} />
      <Input type="number" name="expected" aria-label={t("company_service_optional_amount", "Expected amount (optional)")} defaultValue={row.expected ?? ""} min="0" max="9999999999.99" step="0.01" placeholder={t("company_service_optional_amount", "Expected amount (optional)")} />
      {rows.length > 1 ? <Button type="button" variant="secondary" onClick={() => setRows(rows.filter((item) => item.key !== row.key))}>{t("company_service_remove", "Remove")}</Button> : null}
    </div>)}
    <p className="text-xs text-slate-500">{t("company_service_unknown_help", "Leave amounts blank when they are not yet known. Remove receipt allocations before deleting a procedure.")}</p>
    <p className="text-xs text-slate-500">{t("company_service_procedure_search_help", "Search the surgical catalogue or enter your own procedure.")}</p>
    <div className="flex flex-wrap gap-2">
      <Button type="button" variant="secondary" onClick={() => { setRows([...rows, { key: `new-${nextKey}`, id: 0, description: "", expected: null, patientReference: "" }]); setNextKey(nextKey + 1); }}>{t("company_service_add_procedure", "Add procedure")}</Button>
      <Button disabled={pending}><Save className="h-4 w-4" />{pending ? t("saving", "Saving") : t("company_service_save", "Save service")}</Button>
    </div>
  </form>;
}

function allocationTotal(values: Record<number, string>): string | null {
  const entries = Object.values(values).filter(Boolean);
  if (!entries.length) return null;
  if (entries.some((value) => !/^(?:\d+(?:\.\d{0,2})?|\.\d{1,2})$/.test(value))) return "";
  const cents = entries.reduce((sum, value) => {
    const [whole, fraction = ""] = value.split(".");
    return sum + BigInt(whole || "0") * BigInt(100) + BigInt((fraction + "00").slice(0, 2));
  }, BigInt(0));
  return `${cents / BigInt(100)}.${String(cents % BigInt(100)).padStart(2, "0")}`;
}

export function ReceiptEditor({ action, service, accounts, records, requestKey, today, translations }: {
  action: Action;
  service: ReceiptService;
  accounts: ServiceOptions["accounts"];
  records: ServiceOptions["availableRecords"];
  requestKey: string;
  today: string;
  translations: TranslationMap;
}) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [mode, setMode] = useState<"new" | "existing">(accounts.length ? "new" : "existing");
  const [amount, setAmount] = useState("");
  const [allocations, setAllocations] = useState<Record<number, string>>({});
  const calculated = allocationTotal(allocations);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  return <form action={formAction} className="mt-4 space-y-3">
    {state.status === "error" ? <p role="alert" className="rounded bg-rose-50 p-3 text-sm text-rose-700">{state.message}</p> : null}
    <input type="hidden" name="request_key" value={requestKey} />
    <label className="block space-y-1 text-sm">{t("company_service_receipt_mode", "How to record the receipt")}
      <select className={selectClass} value={mode} onChange={(event) => setMode(event.target.value === "existing" ? "existing" : "new")}>
        <option value="new">{t("company_service_create_movement", "Create a new income movement")}</option>
        <option value="existing">{t("company_service_link_movement", "Associate an existing income movement")}</option>
      </select>
    </label>
    {mode === "existing" ? <label className="block space-y-1 text-sm">{t("company_service_existing_movement", "Existing movement")}
      <select className={selectClass} name="record_id" defaultValue="" required>
        <option value="">{t("company_service_select", "Select")}</option>
        {records.map((record) => <option key={record.id} value={record.id}>{record.date} · {record.description} · {t("company_service_available", "Available")}: {record.available} € / {record.total} €</option>)}
      </select>
      {!records.length ? <span className="block text-slate-500">{t("company_service_no_movements", "No paid income movements with an available amount for this entity.")}</span> : null}
    </label> : null}
    <div className="grid gap-3 sm:grid-cols-3">
      <label className="space-y-1 text-sm">{t("company_service_receipt_amount", "Amount received")}
        <Input type="number" name="amount" min="0.01" max={service.outstanding || "9999999999.99"} step="0.01" value={calculated ?? amount} readOnly={calculated !== null} onChange={(event) => setAmount(event.target.value)} required />
      </label>
      {mode === "new" ? <><label className="space-y-1 text-sm">{t("company_service_receipt_date", "Receipt date")}
        <Input type="date" name="payment_date" defaultValue={today} max={today} required />
      </label>
      <label className="space-y-1 text-sm">{t("company_field_bank_account", "Bank account")}
        <select className={selectClass} name="bank_account" defaultValue="" required>
          <option value="">{t("company_service_select", "Select")}</option>
          {accounts.map((account) => <option key={account.id} value={account.id}>{account.label}</option>)}
        </select>
      </label></> : null}
    </div>
    {mode === "new" && !accounts.length ? <Link href="/tracker/company/bank-accounts/add/" className="text-sm text-emerald-700 underline">{t("company_service_add_account", "Add a bank account first")}</Link> : null}
    <p className="text-sm">{t("company_service_allocation_help", "Optionally allocate the entire receipt to procedures below. Leave all blank to record only the total.")}</p>
    {service.procedures.map((p) => <label key={p.id} className="grid items-center gap-2 text-sm sm:grid-cols-[1fr_10rem]">
      <span>{p.description} ({t("company_service_allocated", "Allocated")}: {p.allocated} €)</span>
      <input type="hidden" name="procedure_id" value={p.id} />
      <Input type="number" name="allocation" min="0.01" max="9999999999.99" step="0.01" value={allocations[p.id] || ""} onChange={(event) => setAllocations({ ...allocations, [p.id]: event.target.value })} aria-label={`${p.description} — ${t("company_service_receipt_amount", "Amount received")}`} />
    </label>)}
    {service.expected === null ? <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" name="close" className="mt-1" />
      {t("company_service_close_unknown", "Mark the service as fully settled, even though its expected total is unknown.")}
    </label> : null}
    <p className="text-xs text-slate-500">{mode === "new" ? t("company_service_receipt_help", "This records money already received, increases the selected account balance and creates an income movement. Review its fiscal details separately.") : t("company_service_link_help", "Associating an existing movement does not create another movement or change the account balance.")}</p>
    <Button disabled={pending}><Save className="h-4 w-4" />{pending ? t("saving", "Saving") : t("company_service_record_receipt", "Record receipt")}</Button>
  </form>;
}

export function AllocationEditor({ action, service, receipt, translations }: {
  action: Action;
  service: AllocationService;
  receipt: Service["receipts"][number];
  translations: TranslationMap;
}) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [amount, setAmount] = useState(receipt.amount);
  const [allocations, setAllocations] = useState<Record<number, string>>(
    () => Object.fromEntries(receipt.allocations.map((a) => [a.procedure, a.amount])),
  );
  const calculated = allocationTotal(allocations);
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  return <form action={formAction} className="mt-3 space-y-3">
    {state.status === "error" ? <p role="alert" className="rounded bg-rose-50 p-3 text-sm text-rose-700">{state.message}</p> : null}
    <p>{t("company_service_allocation_help", "Optionally allocate the entire receipt to procedures below. Leave all blank to record only the total.")}</p>
    <label className="block space-y-1">{t("company_service_receipt_amount", "Amount received")}
      <Input type="number" name="amount" min="0.01" max="9999999999.99" step="0.01" value={calculated ?? amount} readOnly={calculated !== null} onChange={(event) => setAmount(event.target.value)} required />
    </label>
    {receipt.createdRecord ? <p className="text-xs text-slate-500">{t("company_service_correct_created", "To correct the amount of a generated movement, remove this receipt and record it again.")}</p> : null}
    {service.procedures.map((p) => <label key={p.id} className="grid items-center gap-2 sm:grid-cols-[1fr_10rem]">
      <span>{p.description}</span>
      <input type="hidden" name="procedure_id" value={p.id} />
      <Input type="number" name="allocation" min="0.01" step="0.01" max="9999999999.99" value={allocations[p.id] || ""} onChange={(event) => setAllocations({ ...allocations, [p.id]: event.target.value })} aria-label={`${p.description} — ${t("company_service_receipt_amount", "Amount received")}`} />
    </label>)}
    <Button disabled={pending}><Save className="h-4 w-4" />{pending ? t("saving", "Saving") : t("company_service_save_allocations", "Save allocations")}</Button>
  </form>;
}

export function ConfirmButton({ action, label, message, confirmLabel }: { action: Action; label: string; message: string; confirmLabel: string }) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  return <details>
    <summary className="cursor-pointer text-sm font-medium text-rose-700">{label}</summary>
    <form action={formAction} className="mt-2 space-y-2 rounded border border-rose-200 bg-rose-50 p-3 text-sm">
      <p>{message}</p>
      {state.status === "error" ? <p role="alert" className="text-rose-700">{state.message}</p> : null}
      <label className="flex items-start gap-2"><input type="checkbox" name="confirm" required className="mt-1" />{confirmLabel}</label>
      <Button variant="danger" size="sm" disabled={pending}>{label}</Button>
    </form>
  </details>;
}

export function ReopenButton({ action, translations }: { action: Action; translations: TranslationMap }) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  return <form action={formAction} className="space-y-2">
    {state.status === "error" ? <p role="alert" className="text-sm text-rose-700">{state.message}</p> : null}
    <Button variant="secondary" disabled={pending}>{translate(translations, "company_service_reopen", "Reopen service")}</Button>
  </form>;
}
