import Link from "next/link";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { FinancialFlowSteps } from "@/components/financial-flow-steps";
import { translate } from "@/lib/i18n";
import { ServiceEditor } from "../service-forms";
import { saveService } from "../actions";
import { surgicalProcedures } from "../procedure-catalog";
import { getServiceWorkspace } from "../service-workspace";

export default async function RegisterServicePage() {
  const { bootstrap, payload } = await getServiceWorkspace();
  if (!bootstrap || !bootstrap.companyAccess?.canManageRecords || !payload) redirect("/tracker/company/");
  const t = (key: string, fallback: string) => translate(bootstrap.translations, key, fallback);
  const surgicalProcedureSet = new Set<string>(surgicalProcedures);
  const procedureSuggestions = [...new Set(payload.services.flatMap((service) => service.procedures.map((procedure) => procedure.description)))].filter((description) => !surgicalProcedureSet.has(description));

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header>
        <h1 className="text-3xl font-semibold text-slate-950">Registar serviço prestado</h1>
        <p className="mt-2 text-sm text-slate-600">Identifique a entidade, a data, o funcionário e os serviços realizados.</p>
      </header>
      <FinancialFlowSteps kind="service" active="register" translations={bootstrap.translations} />
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold">{t("company_service_new", "New service")}</h2>
        </CardHeader>
        <CardContent>
          {payload.counterparties.length ? (
            <ServiceEditor
              action={saveService.bind(null, null)}
              redirectTo="/tracker/company/services/invoices/?service_created=1"
              counterparties={payload.counterparties}
              employees={payload.employees}
              procedureSuggestions={procedureSuggestions}
              translations={bootstrap.translations}
              today={new Date().toISOString().slice(0, 10)}
            />
          ) : (
            <div className="space-y-3 text-sm text-slate-600">
              <p>{t("company_service_add_entity", "Add an entity first")}</p>
              <Button asChild><Link href="/tracker/company/counterparties/add/">{t("company_service_add_entity", "Add an entity first")}</Link></Button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

