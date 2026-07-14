import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { updateGoalAction } from "@/app/(app)/tracker/goal-actions";
import { GoalForm } from "@/app/(app)/tracker/goal-form";
import { getBootstrap, getGoal } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";

type EditGoalPageProps = {
  params: Promise<{ goalId: string }>;
};

export default async function EditGoalPage({ params }: EditGoalPageProps) {
  const { goalId } = await params;
  const [payload, bootstrap] = await Promise.all([getGoal(goalId), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-medium text-emerald-700">{t("goals", "Goals")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("edit_goal", "Edit goal")}</h1>
      </header>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.goal.name}</h2>
        </CardHeader>
        <CardContent>
          <GoalForm
            action={updateGoalAction}
            categoryChoices={payload.categoryChoices}
            goal={payload.goal}
            submitLabel={t("save_goal", "Save goal")}
            translations={translations}
          />
        </CardContent>
      </Card>
    </div>
  );
}
