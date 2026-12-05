import Link from "next/link";
import { redirect } from "next/navigation";
import { Badge, Car, Calculator, Pencil, PlusCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getCompanyMileageCalculator } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import {
  createCompanyMileageAction,
  generateCompanyMileageReimbursementsAction,
  updateCompanyMileageAction,
} from "@/app/(app)/tracker/company/company-actions";
import { MileageMapActions } from "@/app/(app)/tracker/company/mileage-map-generator";
import { MileageCalculatorForm } from "@/app/(app)/tracker/company/calculators/mileage/mileage-calculator-form";

export default async function CompanyMileageCalculatorPage({ searchParams }: { searchParams: Promise<{ edit?: string }> }) {
  const query = await searchParams;
  const [payload, bootstrap] = await Promise.all([getCompanyMileageCalculator(query.edit), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const canCalculate = payload.employeesCount > 0 && payload.vehiclesCount > 0;
  const today = new Date();

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">
            {translate(translations, "company_calculator", "Calculator")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
            {translate(translations, "company_mileage_title", "Trip log")}
          </h1>
          <p className="mt-2 text-sm text-slate-600">
            {translate(translations, "company_mileage_description", "Travel expense linked to employee and vehicle.")}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href="/tracker/company/employees/" title={translate(translations, "company_active_employees", "Active employees")}>
              <Badge className="h-4 w-4" />
              {translate(translations, "company_employees", "Employees")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/vehicles/" title={translate(translations, "company_active_vehicles", "Active vehicles")}>
              <Car className="h-4 w-4" />
              {translate(translations, "company_vehicles", "Vehicles")}
            </Link>
          </Button>
        </div>
      </section>

      {!canCalculate ? (
        <section className="grid gap-3 sm:grid-cols-2">
          {payload.context.setup.map((item) => (
            <Link key={item.label} href={item.url} className="rounded-md border border-amber-200 bg-amber-50 p-4 text-amber-950 hover:bg-amber-100">
              <div className="flex items-start gap-3">
                <PlusCircle className="mt-0.5 h-5 w-5" />
                <div>
                  <strong>{item.label}</strong>
                  <p className="mt-1 text-sm text-amber-800">{item.value}</p>
                </div>
              </div>
            </Link>
          ))}
        </section>
      ) : null}

      <MileageMapActions
        action={generateCompanyMileageReimbursementsAction}
        canExport={payload.profile.access.canViewReports}
        employees={payload.exportEmployees}
        year={today.getFullYear()}
        month={today.getMonth() + 1}
        translations={translations}
      />

      <Card id="trip-records">
        <CardHeader>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-lg font-semibold text-slate-950">Registos de deslocações</h2>
              <p className="text-sm text-slate-500">
                Consulte os últimos registos e escolha <strong>Editar</strong>. Registos já incluídos num reembolso ficam bloqueados.
              </p>
            </div>
            <span className="text-sm font-medium text-slate-500">{payload.trips.length} registos</span>
          </div>
        </CardHeader>
        <CardContent className="space-y-2">
          {payload.trips.length ? payload.trips.map((trip) => (
            <div key={trip.id} className="grid gap-3 rounded-md border border-slate-200 p-3 md:grid-cols-[10rem_1fr_auto] md:items-center">
              <div>
                <strong className="block text-sm text-slate-950">{trip.tripDate}</strong>
                <span className="text-xs text-slate-500">{trip.employee}</span>
              </div>
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-950">
                  {[trip.origin, trip.destination].filter(Boolean).join(" → ") || trip.purpose}
                </p>
                <p className="truncate text-xs text-slate-500">
                  {trip.purpose} · {trip.kilometers} km · {trip.vehicle}
                </p>
              </div>
              <div className="flex items-center gap-3 md:justify-end">
                <strong className="text-sm text-slate-950">{trip.totalAmount} €</strong>
                {trip.canEdit ? (
                  <Button asChild size="sm" variant="secondary">
                    <Link href={`/tracker/company/calculators/mileage/?edit=${trip.id}#trip-form`}>
                      <Pencil className="h-3.5 w-3.5" />
                      Editar
                    </Link>
                  </Button>
                ) : (
                  <span className="text-xs text-slate-500">Já reembolsada</span>
                )}
              </div>
            </div>
          )) : (
            <p className="py-5 text-center text-sm text-slate-500">Ainda não existem deslocações registadas.</p>
          )}
        </CardContent>
      </Card>

      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card id="trip-form">
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {payload.editingMileage
                ? "Editar registo de deslocação"
                : translate(translations, "company_trip_data", "Trip data")}
            </h2>
            <p className="text-sm text-slate-500">
              {payload.editingMileage
                ? "Altere os dados abaixo e guarde. A deslocação não será duplicada."
                : translate(translations, "company_execute_when_paid", "Trips are recorded without creating a financial movement.")}
            </p>
          </CardHeader>
          <CardContent>
            <MileageCalculatorForm
              action={payload.editingMileage ? updateCompanyMileageAction.bind(null, payload.editingMileage.id) : createCompanyMileageAction}
              fields={payload.fields}
              options={payload.options}
              translations={translations}
              editing={Boolean(payload.editingMileage)}
            />
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">{payload.context.primary.label}</h2>
            </CardHeader>
            <CardContent>
              <strong className="text-3xl font-semibold text-slate-950">{payload.context.primary.value}</strong>
              <p className="mt-2 text-sm text-slate-500">{payload.context.primary.note}</p>
            </CardContent>
          </Card>

          <section className="grid gap-3">
            {payload.context.summary.map((item) => (
              <Card key={item.label}>
                <CardContent className="p-4">
                  <p className="text-sm font-medium text-slate-500">{item.label}</p>
                  <strong className="mt-1 block text-xl font-semibold text-slate-950">{item.value}</strong>
                  <p className="mt-1 text-xs text-slate-500">{item.note}</p>
                </CardContent>
              </Card>
            ))}
          </section>

          {payload.context.empty ? (
            <Card>
              <CardContent className="flex flex-col items-center gap-3 py-10 text-center">
                <Calculator className="h-8 w-8 text-slate-400" />
                <div>
                  <p className="font-medium text-slate-950">{payload.context.empty_title}</p>
                  <p className="mt-1 text-sm text-slate-500">{payload.context.empty_note}</p>
                </div>
              </CardContent>
            </Card>
          ) : (
            <>
              {payload.context.sections.map((section) => (
                <Card key={section.title}>
                  <CardHeader>
                    <h2 className="text-lg font-semibold text-slate-950">{section.title}</h2>
                  </CardHeader>
                  <CardContent className="space-y-2">
                    {section.rows.map((row) => (
                      <div key={`${section.title}-${row.label}`} className="rounded-md border border-slate-200 px-3 py-2">
                        <span className="flex items-center justify-between gap-3">
                          <strong className="truncate text-sm text-slate-950">{row.label}</strong>
                          <span className="text-sm font-semibold">{row.primary}</span>
                        </span>
                        <span className="mt-1 block text-xs text-slate-500">{row.secondary}</span>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              ))}

              <Card>
                <CardHeader>
                  <h2 className="text-lg font-semibold text-slate-950">{payload.context.recent_title}</h2>
                </CardHeader>
                <CardContent className="space-y-2">
                  {payload.context.recent_trips.map((trip) => (
                    <div key={trip.id} className="rounded-md border border-slate-200 px-3 py-2">
                      <span className="flex items-center justify-between gap-3">
                        <strong className="truncate text-sm text-slate-950">{trip.label}</strong>
                        <span className="text-sm font-semibold">{trip.secondary}</span>
                      </span>
                      <span className="mt-1 block text-xs text-slate-500">
                        {trip.date} · {trip.primary} · {trip.detail}
                      </span>
                      {trip.canEdit ? (
                        <Button asChild size="sm" variant="secondary" className="mt-2">
                          <Link href={`/tracker/company/calculators/mileage/?edit=${trip.id}`}>
                            <Pencil className="h-3.5 w-3.5" />
                            Editar
                          </Link>
                        </Button>
                      ) : null}
                    </div>
                  ))}
                </CardContent>
              </Card>
            </>
          )}
        </div>
      </section>
    </div>
  );
}
