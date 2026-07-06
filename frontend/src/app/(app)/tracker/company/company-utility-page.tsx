import Link from "next/link";
import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { getCompanyOverview } from "@/lib/django/bootstrap";

type CompanyUtilityPageProps = {
  eyebrow: string;
  title: string;
  description: string;
  actions: Array<{ href: string; label: string }>;
};

export async function CompanyUtilityPage({ eyebrow, title, description, actions }: CompanyUtilityPageProps) {
  const payload = await getCompanyOverview();
  if (!payload) {
    redirect("/");
  }
  if (payload.needsSetup) {
    redirect("/tracker/company/setup/");
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{eyebrow}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{title}</h1>
        <p className="mt-2 text-sm text-slate-600">{description}</p>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.profile?.displayName}</h2>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {actions.map((action) => (
            <Button key={action.href} asChild variant="secondary">
              <Link href={action.href}>{action.label}</Link>
            </Button>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
