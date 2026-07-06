import Link from "next/link";
import { redirect } from "next/navigation";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getCompanyResourceDetail } from "@/lib/django/bootstrap";
import { deleteCompanyResourceAction } from "@/app/(app)/tracker/company/company-actions";

type DeleteCompanyResourcePageProps = {
  params: Promise<{ resource: string; itemId: string }>;
};

export default async function DeleteCompanyResourcePage({ params }: DeleteCompanyResourcePageProps) {
  const { resource, itemId } = await params;
  const payload = await getCompanyResourceDetail(resource, itemId);
  if (!payload) {
    redirect("/");
  }
  const action = deleteCompanyResourceAction.bind(null, resource, Number(itemId));

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">{payload.resource.title}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Delete item</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.item.title}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-600">This action uses Django deletion rules and side effects.</p>
          <form action={action} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <Trash2 className="h-4 w-4" />
              Delete
            </Button>
            <Button asChild variant="secondary">
              <Link href={`/tracker/company/${resource}/${itemId}/`}>Cancel</Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
