import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { createGoalAction } from "@/app/(app)/tracker/goal-actions";
import { GoalForm } from "@/app/(app)/tracker/goal-form";
import { getGoals } from "@/lib/django/bootstrap";

export default async function CreateGoalPage() {
  const payload = await getGoals();
  if (!payload) {
    redirect("/");
  }

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-medium text-emerald-700">Goals</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Add goal</h1>
      </header>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Target details</h2>
        </CardHeader>
        <CardContent>
          <GoalForm action={createGoalAction} categoryChoices={payload.categoryChoices} submitLabel="Create goal" />
        </CardContent>
      </Card>
    </div>
  );
}
