import Link from "next/link";
import { redirect } from "next/navigation";
import { UserMinus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getTeam } from "@/lib/django/bootstrap";
import { removeTeamMemberAction } from "@/app/(app)/team/team-actions";

type RemoveMemberPageProps = {
  params: Promise<{ teamCode: string; memberId: string }>;
};

export default async function RemoveMemberPage({ params }: RemoveMemberPageProps) {
  const { teamCode, memberId } = await params;
  const payload = await getTeam(teamCode);
  if (!payload) {
    redirect("/");
  }
  const member = payload.team.members?.find((row) => row.id === Number(memberId));
  const action = removeTeamMemberAction.bind(null, teamCode, Number(memberId));

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">Teams</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Remove member</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{payload.team.name}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-600">
            {member ? `Remove ${member.username} from this team?` : "Remove this member from the team?"}
          </p>
          <form action={action} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <UserMinus className="h-4 w-4" />
              Remove
            </Button>
            <Button asChild variant="secondary">
              <Link href={`/tracker/team-details/${teamCode}/`}>Cancel</Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
