import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { createGoalAction } from "@/app/(app)/tracker/goal-actions";
import { GoalForm } from "@/app/(app)/tracker/goal-form";
import { getBootstrap, getGoals } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";

export default async function CreateGoalPage() {
  const [payload, bootstrap] = await Promise.all([getGoals(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-medium text-emerald-700">{t("goals", "Goals")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("add_goal", "Add goal")}</h1>
      </header>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{t("goal_target_details", "Target details")}</h2>
        </CardHeader>
        <CardContent>
          <GoalForm
            action={createGoalAction}
            categoryChoices={payload.categoryChoices}
            submitLabel={t("create_goal", "Create goal")}
            translations={translations}
          />
        </CardContent>
      </Card>
    </div>
  );
}
