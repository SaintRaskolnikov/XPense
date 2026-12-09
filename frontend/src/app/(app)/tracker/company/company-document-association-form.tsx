"use client";

import { useActionState, useMemo, useState } from "react";
import { FileSearch } from "lucide-react";
import { Button } from "@/components/ui/button";
import { associateCompanyDocumentAction } from "@/app/(app)/tracker/company/company-actions";
import { initialMutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";
import type { CompanyDocumentOption, CompanyMissingDocumentRecord } from "@/types/xpense";

const selectClass =
  "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

function decimal(value: string) {
  const parsed = Number(String(value || "").replace(",", "."));
  return Number.isFinite(parsed) ? parsed : 0;
}

export function CompanyDocumentAssociationForm({
  records,
  documents,
  selectedRecordId,
  translations,
}: {
  records: CompanyMissingDocumentRecord[];
  documents: CompanyDocumentOption[];
  selectedRecordId?: number | null;
  translations?: TranslationMap;
}) {
  const [state, action, pending] = useActionState(associateCompanyDocumentAction, initialMutationState);
  const [recordId, setRecordId] = useState(String(selectedRecordId || records[0]?.id || ""));
  const [documentId, setDocumentId] = useState("");
  const [resolution, setResolution] = useState("");
  const [note, setNote] = useState("");
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const conflict = useMemo(() => {
    const record = records.find((item) => String(item.id) === recordId);
    const document = documents.find((item) => String(item.id) === documentId);
    if (!record || !document || !document.extractedTotal) return null;
    const movement = decimal(record.totalAmount) + decimal(record.withholdingAmount);
    const invoice = decimal(document.extractedTotal);
    return Math.abs(movement - invoice) < 0.005 ? null : { record, document, movement, invoice };
  }, [records, documents, recordId, documentId]);

  if (!records.length || !documents.length) return null;

  return (
    <form action={action} className="space-y-4">
      {state.status !== "idle" ? (
        <p className={`rounded-md border px-3 py-2 text-sm ${
          state.status === "success"
            ? "border-emerald-200 bg-emerald-50 text-emerald-700"
            : "border-rose-200 bg-rose-50 text-rose-700"
        }`}>{state.message}</p>
      ) : null}
      <div className="grid gap-4 md:grid-cols-2">
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("company_movement", "Movimento")}</span>
          <select name="record_id" value={recordId} onChange={(event) => {
            setRecordId(event.target.value);
            setResolution("");
          }} className={selectClass} required>
            <option value="">{t("company_select_optional", "Selecionar...")}</option>
            {records.map((record) => <option key={record.id} value={record.id}>{record.label}</option>)}
          </select>
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{t("company_existing_document", "Documento existente")}</span>
          <select name="document_id" value={documentId} onChange={(event) => {
            setDocumentId(event.target.value);
            setResolution("");
          }} className={selectClass} required>
            <option value="">{t("company_select_optional", "Selecionar...")}</option>
            {documents.map((document) => (
              <option key={document.id} value={document.id}>
                {document.title}{document.extractedTotal ? ` · ${document.extractedTotal} €` : ""}
              </option>
            ))}
          </select>
        </label>
      </div>
      {conflict ? (
        <div className="space-y-3 rounded-md border border-amber-200 bg-amber-50 p-3 text-sm">
          <p className="font-medium text-amber-900">
            {t(
              "company_document_amount_conflict",
              `O movimento tem ${conflict.movement.toFixed(2)} € e o documento ${conflict.invoice.toFixed(2)} €. Como quer resolver?`,
            )}
          </p>
          <label className="flex gap-2">
            <input type="radio" name="document_amount_resolution" value="replace" checked={resolution === "replace"} onChange={() => setResolution("replace")} required />
            <span>{t("company_document_amount_use_document", "Substituir os valores do movimento pelos valores da fatura")}</span>
          </label>
          <label className="flex gap-2">
            <input type="radio" name="document_amount_resolution" value="keep" checked={resolution === "keep"} onChange={() => setResolution("keep")} required />
            <span>{t("company_document_amount_keep_movement", "Manter o valor do movimento")}</span>
          </label>
          {resolution === "keep" ? (
            <label className="block space-y-1.5">
              <span className="font-medium text-amber-900">{t("company_document_discrepancy_note", "Nota explicativa")}</span>
              <textarea
                name="document_discrepancy_note"
                value={note}
                onChange={(event) => setNote(event.target.value)}
                rows={3}
                required
                className="w-full rounded-md border border-amber-300 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
              />
            </label>
          ) : null}
        </div>
      ) : null}
      <Button disabled={pending || !recordId || !documentId || Boolean(conflict && !resolution)}>
        <FileSearch className="h-4 w-4" />
        {pending ? t("saving", "A guardar") : t("company_link_existing_document", "Associar documento")}
      </Button>
    </form>
  );
}
