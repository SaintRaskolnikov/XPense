import Link from "next/link";
import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyRecordHistory } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { CompanyRecordHistoryEntry } from "@/app/(app)/tracker/company/company-record-history-entry";

export default async function CompanyRecordHistoryPage({ searchParams }: { searchParams: Promise<{ page?: string }> }) {
  const query = await searchParams;
  const [history, bootstrap] = await Promise.all([getCompanyRecordHistory(query.page || "1"), getBootstrap()]);
  if (!history || !bootstrap) redirect("/tracker/company/");
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <Card>
        <CardHeader>
          <h1 className="text-xl font-semibold">{translate(bootstrap.translations, "company_record_history", "Record history")}</h1>
          <p className="text-sm text-slate-500">{translate(bootstrap.translations, "company_record_history_help", "Changes recorded from this feature onward. Older records may not have history.")}</p>
        </CardHeader>
        <CardContent className="space-y-2">
          {history.events.map((event) => (
            <CompanyRecordHistoryEntry key={event.id} entry={event} translations={bootstrap.translations} />
          ))}
        </CardContent>
      </Card>
      <div className="flex gap-4 text-sm">
        {history.page > 1 ? <Link className="underline" href={`?page=${history.page - 1}`}>←</Link> : null}
        <span>{history.page} / {history.pages}</span>
        {history.page < history.pages ? <Link className="underline" href={`?page=${history.page + 1}`}>→</Link> : null}
      </div>
    </div>
  );
}
