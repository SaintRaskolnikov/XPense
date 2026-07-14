import Link from "next/link";
import { Edit, Flag, PlusCircle, Trash2 } from "lucide-react";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getGoals } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";

export default async function GoalsPage() {
  const [payload, bootstrap] = await Promise.all([getGoals(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const language = bootstrap.user.language;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{t("goals", "Goals")}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("goals_progress", "Savings progress")}</h1>
          <p className="mt-2 text-sm text-slate-600">
            {t("goals_progress_help", "Plan targets and keep progress tied to Django validation.")}
          </p>
        </div>
        <Button asChild>
          <Link href="/tracker/goals-create/">
            <PlusCircle className="h-4 w-4" />
            {t("add_goal", "Add goal")}
          </Link>
        </Button>
      </section>

      <section className="grid gap-4 md:grid-cols-4">
        {[
          [t("goals_total", "Total goals"), String(payload.summary.totalGoals)],
          [t("completed_label", "Completed"), String(payload.summary.completedGoals)],
          [t("goals_average_progress", "Average progress"), `${payload.summary.averageProgress}%`],
          [t("target_amount", "Target amount"), money(payload.summary.totalTargetAmount, language)],
        ].map(([label, value]) => (
          <Card key={label}>
            <CardHeader>
              <p className="text-sm font-medium text-slate-500">{label}</p>
            </CardHeader>
            <CardContent>
              <strong className="text-2xl font-semibold text-slate-950">{value}</strong>
            </CardContent>
          </Card>
        ))}
      </section>

      {payload.goals.length ? (
        <section className="grid gap-4 xl:grid-cols-2">
          {payload.goals.map((goal) => (
            <Card key={goal.id}>
              <CardHeader className="flex flex-row items-start justify-between gap-3">
                <div className="min-w-0">
                  <h2 className="truncate text-lg font-semibold text-slate-950">{goal.name}</h2>
                  <p className="mt-1 text-sm text-slate-500">
                    {formatTranslation(translations, "goal_target_date_meta", "{category} · target {date}", {
                      category: goal.category,
                      date: shortDate(goal.targetDate, language),
                    })}
                  </p>
                </div>
                <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
                  {goal.progressValue}%
                </span>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                  <div className="h-full bg-emerald-600" style={{ width: `${goal.progressPercent}%` }} />
                </div>
                <div className="grid grid-cols-3 gap-3 text-sm">
                  <div>
                    <span className="block text-slate-500">{t("current_amount", "Current")}</span>
                    <strong>{money(goal.currentAmount, language)}</strong>
                  </div>
                  <div>
                    <span className="block text-slate-500">{t("target_amount", "Target")}</span>
                    <strong>{money(goal.targetAmount, language)}</strong>
                  </div>
                  <div>
                    <span className="block text-slate-500">{t("remaining_label", "Remaining")}</span>
                    <strong>{money(goal.remainingAmount, language)}</strong>
                  </div>
                </div>
                {goal.description ? <p className="text-sm text-slate-600">{goal.description}</p> : null}
                <div className="flex flex-wrap gap-2">
                  <Button asChild variant="secondary" size="sm">
                    <Link href={`/tracker/goals-edit/${goal.id}/`}>
                      <Edit className="h-4 w-4" />
                      {t("edit", "Edit")}
                    </Link>
                  </Button>
                  <Button asChild variant="danger" size="sm">
                    <Link href={`/tracker/goals-delete/${goal.id}/`}>
                      <Trash2 className="h-4 w-4" />
                      {t("delete", "Delete")}
                    </Link>
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </section>
      ) : (
        <Card>
          <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
            <Flag className="h-8 w-8 text-slate-400" />
            <p className="text-sm text-slate-500">{t("no_goals_available", "No goals yet.")}</p>
            <Button asChild>
              <Link href="/tracker/goals-create/">{t("create_goal", "Create goal")}</Link>
            </Button>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
