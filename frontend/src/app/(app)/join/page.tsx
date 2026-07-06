import Link from "next/link";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { joinTeamAction } from "@/app/(app)/team/team-actions";
import { JoinTeamForm } from "@/app/(app)/team/join-team-form";

export default function JoinTeamPage() {
  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Teams</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Join team</h1>
        <p className="mt-2 text-sm text-slate-600">Enter the six-character team code shared by the creator.</p>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Team code</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <JoinTeamForm action={joinTeamAction} />
          <Button asChild variant="secondary">
            <Link href="/team/list/">Back to teams</Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
