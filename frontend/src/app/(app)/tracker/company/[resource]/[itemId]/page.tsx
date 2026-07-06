import Link from "next/link";
import { redirect } from "next/navigation";
import { Edit, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getCompanyResourceDetail } from "@/lib/django/bootstrap";

type CompanyResourceDetailPageProps = {
  params: Promise<{ resource: string; itemId: string }>;
};

export default async function CompanyResourceDetailPage({ params }: CompanyResourceDetailPageProps) {
  const { resource, itemId } = await params;
  const payload = await getCompanyResourceDetail(resource, itemId);
  if (!payload) {
    redirect("/");
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{payload.resource.title}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{payload.item.title}</h1>
          <p className="mt-2 text-sm text-slate-600">{payload.item.subtitle}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild>
            <Link href={`/tracker/company/${resource}/${itemId}/edit/`}>
              <Edit className="h-4 w-4" />
              Edit
            </Link>
          </Button>
          <Button asChild variant="danger">
            <Link href={`/tracker/company/${resource}/${itemId}/delete/`}>
              <Trash2 className="h-4 w-4" />
              Delete
            </Link>
          </Button>
        </div>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Fields</h2>
        </CardHeader>
        <CardContent className="grid gap-4 md:grid-cols-2">
          {payload.fields.map((field) => (
            <div key={field.name} className="rounded-md border border-slate-200 bg-white px-3 py-2">
              <span className="block text-xs font-medium uppercase tracking-wide text-slate-500">{field.label}</span>
              <span className="mt-1 block break-words text-sm text-slate-950">
                {Array.isArray(field.value) ? field.value.join(", ") : String(field.value || "")}
              </span>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
