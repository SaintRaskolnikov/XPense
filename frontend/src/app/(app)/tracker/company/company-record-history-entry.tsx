import { translate, type TranslationMap } from "@/lib/i18n";

type Props = {
  entry: { action: string; at: string; actor: string; snapshot: Record<string, unknown> };
  translations?: TranslationMap;
};

export function CompanyRecordHistoryEntry({ entry, translations }: Props) {
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const fields: Array<[string, string, string]> = [
    ["description", "company_field_description", "Description"],
    ["total_amount", "company_field_total_amount", "Total"],
    ["payment_status", "company_field_payment_status", "Payment status"],
    ["payer_name", "company_field_payer_employee", "Employee payer"],
    ["bank_name", "company_field_bank_account", "Bank account"],
    ["document_title", "company_field_document", "Document"],
    ["document_file", "company_field_file", "File"],
    ["document_status", "company_field_status", "Document status"],
  ];
  return (
    <details className="rounded border border-slate-200 p-3 text-sm">
      <summary className="cursor-pointer">
        {entry.at} · {entry.actor || t("company_history_system", "System")} · {t(`company_history_${entry.action}`, entry.action)} · #{String(entry.snapshot.id || "")} · {String(entry.snapshot.description || "")}
      </summary>
      <dl className="mt-3 grid gap-2 sm:grid-cols-2">
        {fields.map(([name, label, fallback]) => entry.snapshot[name] ? (
          <div key={name}><dt className="text-xs text-slate-500">{t(label, fallback)}</dt><dd className="break-words">{String(entry.snapshot[name])}</dd></div>
        ) : null)}
      </dl>
      <details className="mt-3 text-xs">
        <summary className="cursor-pointer">{t("company_history_full_details", "Full recorded details")}</summary>
        <pre className="mt-2 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(entry.snapshot, null, 2)}</pre>
      </details>
    </details>
  );
}
