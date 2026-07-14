import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, ArrowLeftRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";

export default async function SwitchToPersonalPage() {
  const bootstrap = await getBootstrap();
  if (!bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">
          {translate(translations, "company_workspace", "Company workspace")}
        </p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
          {translate(translations, "company_switch_to_personal_title", "Switch to personal finance")}
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          {translate(translations, "company_switch_to_personal_help", "You are leaving the company workspace. Company actions, records and calculators stay available when you return.")}
        </p>
      </section>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <ArrowLeftRight className="h-5 w-5 text-slate-500" />
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_confirm_workspace_switch", "Confirm workspace switch")}
            </h2>
          </div>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          <Button asChild>
            <Link href="/tracker/dashboard/">
              <ArrowLeftRight className="h-4 w-4" />
              {translate(translations, "personal_finance", "Personal finance")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/">
              <ArrowLeft className="h-4 w-4" />
              {translate(translations, "company", "Company")}
            </Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
