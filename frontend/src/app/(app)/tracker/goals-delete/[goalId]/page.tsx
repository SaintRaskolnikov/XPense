import Link from "next/link";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { deleteGoalAction } from "@/app/(app)/tracker/goal-actions";
import { getBootstrap, getGoal } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";

type DeleteGoalPageProps = {
  params: Promise<{ goalId: string }>;
};

export default async function DeleteGoalPage({ params }: DeleteGoalPageProps) {
  const { goalId } = await params;
  const [payload, bootstrap] = await Promise.all([getGoal(goalId), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <Card>
      <CardHeader>
        <h1 className="text-xl font-semibold text-slate-950">{t("delete_goal", "Delete goal")}</h1>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-slate-600">
          {formatTranslation(translations, "delete_goal_prompt", "Delete {goal}? This cannot be undone.", {
            goal: payload.goal.name,
          })}
        </p>
        <form action={deleteGoalAction} className="flex flex-wrap gap-2">
          <input type="hidden" name="goal_id" value={payload.goal.id} />
          <Button variant="danger">{t("delete", "Delete")}</Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/goals-progress/">{t("cancel", "Cancel")}</Link>
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
