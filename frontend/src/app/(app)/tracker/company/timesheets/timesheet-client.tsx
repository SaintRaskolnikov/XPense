"use client";

import { useEffect, useMemo, useState, useActionState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { CheckCircle2, Clock3, Pencil, Plus, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import { money } from "@/lib/xpense-format";
import type { CompanyTimesheetEntry, CompanyTimesheetPayload } from "@/types/xpense";

type Props = {
  payload: CompanyTimesheetPayload;
  translations: TranslationMap;
  saveAction: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  deleteAction: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
};

const inputClass = "h-11 min-w-0 w-full max-w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";
const textareaClass = "min-h-20 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

function localDateTime(value: string) {
  const date = value ? new Date(value) : new Date();
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function hours(minutes: number) {
  return `${Math.floor(minutes / 60)}h${String(minutes % 60).padStart(2, "0")}`;
}

function categoryLabel(category: string, t: (key: string, fallback: string) => string) {
  const labels: Record<string, [string, string]> = {
    overtime_first: ["company_timesheet_overtime_first", "First overtime hour"],
    overtime_following: ["company_timesheet_overtime_following", "Following overtime hours"],
    night: ["company_timesheet_night", "Night work"],
    inconvenient: ["company_timesheet_inconvenient", "Inconvenient hours"],
    saturday: ["company_timesheet_saturday", "Saturday"],
    sunday: ["company_timesheet_sunday", "Sunday / weekly rest"],
    holiday: ["company_timesheet_holiday", "Holiday"],
  };
  const item = labels[category];
  return item ? t(item[0], item[1]) : category;
}

export function TimesheetClient({ payload, translations, saveAction, deleteAction }: Props) {
  const router = useRouter();
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const [state, formAction, pending] = useActionState(saveAction, initialMutationState);
  const [deleteState, deleteFormAction, deleting] = useActionState(deleteAction, initialMutationState);
  const [editing, setEditing] = useState<CompanyTimesheetEntry | null>(null);
  const [employee, setEmployee] = useState(String(payload.employees[0]?.id || ""));
  const [startedAt, setStartedAt] = useState("");
  const [endedAt, setEndedAt] = useState("");
  const [entity, setEntity] = useState("");
  const [status, setStatus] = useState("approved");
  const [notes, setNotes] = useState("");

  useEffect(() => {
    if (state.status === "success") {
      router.refresh();
    }
  }, [router, state.status]);

  useEffect(() => {
    if (deleteState.status === "success") {
      router.refresh();
    }
  }, [deleteState.status, router]);

  const totals = useMemo(() => payload.entries.reduce((result, entry) => ({
    minutes: result.minutes + entry.durationMinutes,
    overtime: result.overtime + entry.unpaidMinutes,
    paid: result.paid + entry.paidMinutes,
    amount: result.amount + Number(entry.unpaidAmount || 0),
  }), { minutes: 0, overtime: 0, paid: 0, amount: 0 }), [payload.entries]);
  const selectedEmployee = payload.employees.find((item) => String(item.id) === employee);
  const workedDays = new Set(payload.entries.filter((entry) => String(entry.employeeId) === employee).map((entry) => entry.startedAt.slice(0, 10))).size;

  function beginEdit(entry: CompanyTimesheetEntry) {
    setEditing(entry);
    setEmployee(String(entry.employeeId));
    setStartedAt(localDateTime(entry.startedAt));
    setEndedAt(localDateTime(entry.endedAt));
    setEntity(entry.workEntity);
    setStatus(entry.status);
    setNotes(entry.notes);
  }

  return (
    <div className="grid min-w-0 gap-5 xl:grid-cols-[minmax(0,1.05fr)_minmax(0,1.45fr)]">
      <Card className="min-w-0">
        <CardHeader>
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-slate-950">{editing ? t("company_timesheet_edit", "Edit time entry") : t("company_timesheet_add", "Add time entry")}</h2>
              <p className="mt-1 text-sm text-slate-500">{t("company_timesheet_half_hour_help", "Use intervals in full or half hours. The app calculates overtime categories automatically.")}</p>
            </div>
            <Clock3 className="h-5 w-5 text-emerald-700" aria-hidden="true" />
          </div>
        </CardHeader>
        <CardContent>
          <form action={formAction} className="grid min-w-0 gap-4">
            {editing ? <input type="hidden" name="id" value={editing.id} /> : null}
            <label className="grid min-w-0 gap-1.5 text-sm font-medium text-slate-700">
              {t("company_employee", "Employee")}
              <select name="employee" value={employee} onChange={(event) => setEmployee(event.target.value)} className={inputClass} required>
                <option value="">{t("company_timesheet_select_employee", "Select an employee")}</option>
                {payload.employees.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.hourlyRate} €/h</option>)}
              </select>
            </label>
            {selectedEmployee ? (
              <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-sm text-slate-600">
                <strong className="text-slate-900">{selectedEmployee.name}</strong>
                <p className="mt-1">
                  {selectedEmployee.payBasis === "hourly"
                    ? `${selectedEmployee.hourlyRate} €/h · ${selectedEmployee.dailyHours} h/dia · ${selectedEmployee.weeklyHours} h/semana`
                    : `${selectedEmployee.monthlyHours} h/mês`}
                  {" "}· {workedDays} {workedDays === 1 ? "dia registado" : "dias registados"} neste período.
                </p>
                {selectedEmployee.payBasis === "hourly" ? (
                  <Link href="/tracker/company/payroll/" className="mt-2 inline-block font-medium text-emerald-700 underline">
                    Pagar honorários informando os dias trabalhados
                  </Link>
                ) : null}
              </div>
            ) : null}
            <div className="grid min-w-0 gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
              <label className="grid min-w-0 gap-1.5 text-sm font-medium text-slate-700">{t("company_timesheet_start", "Entry")}
                <input name="started_at" type="datetime-local" value={startedAt} onChange={(event) => setStartedAt(event.target.value)} className={inputClass} required />
              </label>
              <label className="grid min-w-0 gap-1.5 text-sm font-medium text-slate-700">{t("company_timesheet_end", "Exit")}
                <input name="ended_at" type="datetime-local" value={endedAt} onChange={(event) => setEndedAt(event.target.value)} className={inputClass} required />
              </label>
            </div>
            <label className="grid min-w-0 gap-1.5 text-sm font-medium text-slate-700">{t("company_timesheet_entity", "Entity / project")}
              <input name="work_entity" value={entity} onChange={(event) => setEntity(event.target.value)} className={inputClass} placeholder={t("company_timesheet_entity_placeholder", "Client, company or project")} />
            </label>
            <div className="grid min-w-0 gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
              <label className="grid min-w-0 gap-1.5 text-sm font-medium text-slate-700">{t("company_timesheet_status", "Status")}
                <select name="status" value={status} onChange={(event) => setStatus(event.target.value)} className={inputClass}>
                  {payload.statusChoices.map((choice) => <option key={choice.code} value={choice.code}>{choice.label}</option>)}
                </select>
              </label>
              <div className="flex min-w-0 flex-wrap items-end gap-2">
                <Button type="submit" disabled={pending || !payload.employees.length}>
                  {pending ? <Clock3 className="h-4 w-4 animate-pulse" /> : editing ? <CheckCircle2 className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
                  {pending ? t("loading", "Loading...") : editing ? t("save", "Save") : t("company_timesheet_add", "Add time entry")}
                </Button>
                {editing ? <Button type="button" variant="secondary" onClick={() => setEditing(null)}><X className="h-4 w-4" />{t("cancel", "Cancel")}</Button> : null}
              </div>
            </div>
            <label className="grid min-w-0 gap-1.5 text-sm font-medium text-slate-700">{t("notes", "Notes")}
              <textarea name="notes" value={notes} onChange={(event) => setNotes(event.target.value)} className={textareaClass} />
            </label>
          </form>
          {state.message ? <p className={`mt-4 rounded-md px-3 py-2 text-sm ${state.status === "error" ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700"}`}>{state.message}</p> : null}
          {deleteState.message ? <p className={`mt-4 rounded-md px-3 py-2 text-sm ${deleteState.status === "error" ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700"}`}>{deleteState.message}</p> : null}
        </CardContent>
      </Card>

      <div className="min-w-0 space-y-5">
        <div className="grid gap-3 sm:grid-cols-4">
          {[
            [t("company_timesheet_total", "Total recorded"), hours(totals.minutes)],
            [t("company_timesheet_unpaid", "Unpaid overtime"), hours(totals.overtime)],
            [t("company_timesheet_paid", "Settled"), hours(totals.paid)],
            [t("company_timesheet_amount", "Outstanding amount"), money(totals.amount)],
          ].map(([label, value]) => <div key={label} className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm"><span className="block text-xs font-medium uppercase tracking-wide text-slate-500">{label}</span><strong className="mt-2 block text-xl text-slate-950">{value}</strong></div>)}
        </div>
        <Card>
          <CardHeader><h2 className="text-lg font-semibold text-slate-950">{payload.periodLabel} · {t("company_timesheet_entries", "Work intervals")}</h2></CardHeader>
          <CardContent>
            {payload.entries.length ? <div className="divide-y divide-slate-100">{payload.entries.map((entry) => (
              <div key={entry.id} className="py-4 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0"><strong className="block text-sm text-slate-950">{entry.employee} · {hours(entry.durationMinutes)}</strong><span className="mt-1 block text-xs text-slate-500">{new Date(entry.startedAt).toLocaleString()} → {new Date(entry.endedAt).toLocaleTimeString()} {entry.workEntity ? ` · ${entry.workEntity}` : ""}</span></div>
                  <div className="flex items-center gap-2"><span className={`rounded-full px-2 py-1 text-xs font-medium ${entry.unpaidMinutes ? "bg-amber-50 text-amber-800" : "bg-emerald-50 text-emerald-700"}`}>{entry.unpaidMinutes ? `${hours(entry.unpaidMinutes)} ${t("company_timesheet_pending", "pending")}` : t("company_timesheet_settled", "Settled")}</span><Button type="button" size="icon" variant="ghost" title={t("edit", "Edit")} onClick={() => beginEdit(entry)}><Pencil className="h-4 w-4" /></Button>{entry.paidMinutes === 0 ? <form action={deleteFormAction}><input type="hidden" name="id" value={entry.id} /><Button type="submit" size="icon" variant="ghost" disabled={deleting} title={t("delete", "Delete")}><Trash2 className="h-4 w-4 text-rose-600" /></Button></form> : null}</div>
                </div>
                {entry.breakdown.length ? <div className="mt-3 flex flex-wrap gap-2">{Array.from(new Set(entry.breakdown.map((row) => row.category))).map((category) => <span key={category} className="rounded-md bg-slate-50 px-2 py-1 text-xs text-slate-600">{categoryLabel(category, t)}</span>)}</div> : null}
                {entry.unpaidAmount !== "0.00" ? <p className="mt-2 text-sm text-slate-600">{t("company_timesheet_outstanding", "Outstanding")}: <strong className="text-slate-950">{money(entry.unpaidAmount)}</strong></p> : null}
              </div>
            ))}</div> : <p className="text-sm text-slate-500">{t("company_timesheet_empty", "No work intervals recorded for this period.")}</p>}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
