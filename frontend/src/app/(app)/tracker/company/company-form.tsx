"use client";

import Link from "next/link";
import { useActionState } from "react";
import { Save } from "lucide-react";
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

  return (
    <form action={formAction} className="space-y-5">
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
      <div className="grid gap-4 md:grid-cols-2">
        {fields.map((field) => {
          const error = fieldError(state, field.name);
          const common = (
            <>
              <span className="text-sm font-medium text-slate-700">{field.label}</span>
              {field.helpText ? <span className="block text-xs text-slate-500">{field.helpText}</span> : null}
              {error ? <span className="text-xs text-rose-600">{error}</span> : null}
            </>
          );
          if (field.type === "textarea") {
            return (
              <label key={field.name} className="space-y-1.5 md:col-span-2">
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
              <label key={field.name} className="space-y-1.5">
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
              <label key={field.name} className="flex h-11 items-center gap-3 self-end rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700">
                <input type="hidden" name="__checkbox" value={field.name} />
                <input name={field.name} type="checkbox" defaultChecked={Boolean(field.value)} className="h-4 w-4" />
                {field.label}
              </label>
            );
          }
          if (field.type === "file") {
            return (
              <label key={field.name} className="space-y-1.5">
                {common}
                <Input name={field.name} type="text" defaultValue={fieldValue(field)} disabled placeholder="Managed by Django secure upload" />
              </label>
            );
          }
          return (
            <label key={field.name} className="space-y-1.5">
              {common}
              <Input
                name={field.name}
                type={field.type === "number" ? "number" : field.type === "date" ? "date" : "text"}
                step={field.type === "number" ? "0.01" : undefined}
                defaultValue={fieldValue(field)}
                required={field.required}
              />
            </label>
          );
        })}
      </div>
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
