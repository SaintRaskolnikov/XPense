"use client";

import { useMemo, useState, useActionState } from "react";
import { Calculator, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { translate, type TranslationMap } from "@/lib/i18n";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import type { CompanyField, CompanyMileageOptionPayload } from "@/types/xpense";

type MileageCalculatorFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  fields: CompanyField[];
  options: CompanyMileageOptionPayload;
  translations?: TranslationMap;
};

const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

const mileageHelpKeys: Record<string, string> = {
  employee: "company_mileage_employee_help",
  vehicle: "company_mileage_vehicle_help",
  trip_date: "company_mileage_trip_date_help",
  bank_account: "company_mileage_bank_help",
  origin: "company_mileage_origin_help",
  destination: "company_mileage_destination_help",
  purpose: "company_mileage_purpose_help",
  kilometers: "company_mileage_kilometers_help",
  rate_per_km: "company_mileage_rate_help",
  notes: "company_mileage_notes_help",
};

function parseDecimal(value: string) {
  const parsed = Number(String(value || "").replace(",", ".").replace(/[^\d.-]/g, ""));
  return Number.isFinite(parsed) ? parsed : 0;
}

function todayValue() {
  return new Date().toISOString().slice(0, 10);
}

export function MileageCalculatorForm({ action, fields, options, translations }: MileageCalculatorFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const fieldMap = useMemo(() => new Map(fields.map((field) => [field.name, field])), [fields]);
  const initialVehicle = String(fieldMap.get("vehicle")?.value || "");
  const initialRate = String(fieldMap.get("rate_per_km")?.value || options.defaultRatePerKm || "0.0000");
  const [vehicleId, setVehicleId] = useState(initialVehicle);
  const [kilometers, setKilometers] = useState(String(fieldMap.get("kilometers")?.value || ""));
  const [rate, setRate] = useState(initialRate);
  const total = parseDecimal(kilometers) * parseDecimal(rate);

  function field(name: string, fallback: string) {
    return translate(translations, `company_field_${name}`, fieldMap.get(name)?.label || fallback);
  }

  function help(name: string) {
    const fallback = fieldMap.get(name)?.helpText || "";
    const key = mileageHelpKeys[name];
    return key ? translate(translations, key, fallback) : fallback;
  }

  function error(name: string) {
    return state.fieldErrors?.[name]?.[0] || null;
  }

  function updateVehicle(nextVehicleId: string) {
    setVehicleId(nextVehicleId);
    const vehicle = options.vehicles.find((item) => String(item.id) === nextVehicleId);
    if (vehicle?.defaultRatePerKm) {
      setRate(vehicle.defaultRatePerKm);
    }
  }

  return (
    <form action={formAction} className="space-y-5">
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}

      <section className="grid gap-4 md:grid-cols-2">
        <label className="min-w-0 space-y-1.5">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("employee", "Employee")}</span>
          {help("employee") ? <span className="block text-xs text-slate-500">{help("employee")}</span> : null}
          <select name="employee" required className={selectClass} title={help("employee")}>
            <option value="">{translate(translations, "company_select_optional", "Select...")}</option>
            {options.employees.map((employee) => (
              <option key={employee.id} value={employee.id}>
                {employee.label}
              </option>
            ))}
          </select>
          {error("employee") ? <span className="text-xs text-rose-600">{error("employee")}</span> : null}
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("vehicle", "Vehicle")}</span>
          {help("vehicle") ? <span className="block text-xs text-slate-500">{help("vehicle")}</span> : null}
          <select
            name="vehicle"
            value={vehicleId}
            required
            className={selectClass}
            title={help("vehicle") || translate(translations, "tooltip_company_mileage_vehicle", "Pick the vehicle to apply its default km rate.")}
            onChange={(event) => updateVehicle(event.target.value)}
          >
            <option value="">{translate(translations, "company_select_optional", "Select...")}</option>
            {options.vehicles.map((vehicle) => (
              <option key={vehicle.id} value={vehicle.id}>
                {vehicle.label}{vehicle.plate ? ` · ${vehicle.plate}` : ""}
              </option>
            ))}
          </select>
          {error("vehicle") ? <span className="text-xs text-rose-600">{error("vehicle")}</span> : null}
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("trip_date", "Trip date")}</span>
          <Input name="trip_date" type="date" defaultValue={String(fieldMap.get("trip_date")?.value || todayValue())} required title={help("trip_date")} />
          {error("trip_date") ? <span className="text-xs text-rose-600">{error("trip_date")}</span> : null}
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("bank_account", "Bank account")}</span>
          {help("bank_account") ? <span className="block text-xs text-slate-500">{help("bank_account")}</span> : null}
          <select name="bank_account" className={selectClass} title={help("bank_account")}>
            <option value="">{translate(translations, "company_use_record_account", "No bank account")}</option>
            {options.bankAccounts.map((account) => (
              <option key={account.id} value={account.id}>
                {account.label}
              </option>
            ))}
          </select>
          {error("bank_account") ? <span className="text-xs text-rose-600">{error("bank_account")}</span> : null}
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("origin", "Origin")}</span>
          <Input name="origin" defaultValue={String(fieldMap.get("origin")?.value || "")} title={help("origin")} />
          {error("origin") ? <span className="text-xs text-rose-600">{error("origin")}</span> : null}
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("destination", "Destination")}</span>
          <Input name="destination" defaultValue={String(fieldMap.get("destination")?.value || "")} title={help("destination")} />
          {error("destination") ? <span className="text-xs text-rose-600">{error("destination")}</span> : null}
        </label>

        <label className="min-w-0 space-y-1.5 md:col-span-2">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("purpose", "Purpose")}</span>
          <Input name="purpose" defaultValue={String(fieldMap.get("purpose")?.value || "")} required title={help("purpose")} />
          {error("purpose") ? <span className="text-xs text-rose-600">{error("purpose")}</span> : null}
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("kilometers", "Kilometres")}</span>
          {help("kilometers") ? <span className="block text-xs text-slate-500">{help("kilometers")}</span> : null}
          <Input
            name="kilometers"
            type="number"
            min="0.01"
            step="0.01"
            value={kilometers}
            required
            title={help("kilometers")}
            onChange={(event) => setKilometers(event.target.value)}
          />
          {error("kilometers") ? <span className="text-xs text-rose-600">{error("kilometers")}</span> : null}
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("rate_per_km", "Rate per km")}</span>
          {help("rate_per_km") ? <span className="block text-xs text-slate-500">{help("rate_per_km")}</span> : null}
          <Input
            name="rate_per_km"
            type="number"
            min="0"
            step="0.0001"
            value={rate}
            required
            title={help("rate_per_km")}
            onChange={(event) => setRate(event.target.value)}
          />
          {error("rate_per_km") ? <span className="text-xs text-rose-600">{error("rate_per_km")}</span> : null}
        </label>

        <label className="min-w-0 space-y-1.5 md:col-span-2">
          <span className="block break-words text-sm font-medium leading-snug text-slate-700">{field("notes", "Notes")}</span>
          <textarea
            name="notes"
            defaultValue={String(fieldMap.get("notes")?.value || "")}
            rows={3}
            title={help("notes")}
            className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
          />
          {error("notes") ? <span className="text-xs text-rose-600">{error("notes")}</span> : null}
        </label>
      </section>

      <div className="rounded-md border border-emerald-200 bg-emerald-50 p-4">
        <p className="text-sm font-medium text-emerald-900">{translate(translations, "company_calculation", "Calculation")}</p>
        <strong className="mt-1 block text-3xl font-semibold text-emerald-950">
          {Number.isFinite(total) ? total.toFixed(2) : "0.00"} EUR
        </strong>
        <p className="mt-1 text-xs text-emerald-700">
          {kilometers || "0"} km x {rate || "0"} EUR/km
        </p>
      </div>

      <Button disabled={pending || options.employees.length === 0 || options.vehicles.length === 0}>
        {pending ? <Calculator className="h-4 w-4 animate-pulse" /> : <Save className="h-4 w-4" />}
        {pending
          ? translate(translations, "saving", "Saving")
          : translate(translations, "company_calculate_and_schedule", "Calculate and register")}
      </Button>
    </form>
  );
}
