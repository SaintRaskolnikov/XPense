import Link from "next/link";
import { redirect } from "next/navigation";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyResourceDetail } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { deleteCompanyResourceAction } from "@/app/(app)/tracker/company/company-actions";

type DeleteCompanyResourcePageProps = {
  params: Promise<{ resource: string; itemId: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export default async function DeleteCompanyResourcePage({ params, searchParams }: DeleteCompanyResourcePageProps) {
  const [{ resource, itemId }, query] = await Promise.all([params, searchParams]);
  const [payload, bootstrap] = await Promise.all([getCompanyResourceDetail(resource, itemId), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  if ((resource === "records" && !payload.profile?.access.canManageRecords)
    || (resource === "documents" && !payload.profile?.access.canManageDocuments)) {
    redirect(`/tracker/company/${resource}/${itemId}/`);
  }
  const translations = bootstrap.translations;
  const action = deleteCompanyResourceAction.bind(null, resource, Number(itemId));

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">{payload.resource.title}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
          {translate(translations, "company_delete_item", "Delete item")}
        </h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.item.title}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          {query.deleteError === "blocked" ? (
            <p role="alert" className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
              {translate(translations, "company_delete_item_blocked", "This item has linked history and could not be deleted.")}
            </p>
          ) : null}
          {query.deleteError === "failed" ? (
            <p role="alert" className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-900">
              {translate(translations, "company_delete_item_failed", "Unable to delete this item. Try again.")}
            </p>
          ) : null}
          <p className="text-sm text-slate-600">
            {translate(translations, "company_delete_item_help", "This action uses Django deletion rules and side effects.")}
          </p>
          <form action={action} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <Trash2 className="h-4 w-4" />
              {translate(translations, "delete", "Delete")}
            </Button>
            <Button asChild variant="secondary">
              <Link href={`/tracker/company/${resource}/${itemId}/`}>
                {translate(translations, "cancel", "Cancel")}
              </Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
