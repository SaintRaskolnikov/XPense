import Link from "next/link";
import { redirect } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { deleteGoalAction } from "@/app/(app)/tracker/goal-actions";
import { getGoal } from "@/lib/django/bootstrap";

type DeleteGoalPageProps = {
  params: Promise<{ goalId: string }>;
};

export default async function DeleteGoalPage({ params }: DeleteGoalPageProps) {
  const { goalId } = await params;
  const payload = await getGoal(goalId);
  if (!payload) {
    redirect("/");
  }

  return (
    <Card>
      <CardHeader>
        <h1 className="text-xl font-semibold text-slate-950">Delete goal</h1>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-slate-600">
          Delete <strong>{payload.goal.name}</strong>? This cannot be undone.
        </p>
        <form action={deleteGoalAction} className="flex flex-wrap gap-2">
          <input type="hidden" name="goal_id" value={payload.goal.id} />
          <Button variant="danger">Delete</Button>
          <Button asChild variant="secondary">
            <Link href="/tracker/goals-progress/">Cancel</Link>
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
