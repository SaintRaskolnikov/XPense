import Image from "next/image";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Edit, PlusCircle, Trash2, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getTeams } from "@/lib/django/bootstrap";

export default async function TeamsListPage() {
  const payload = await getTeams();
  if (!payload) {
    redirect("/");
  }

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">Teams</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Shared money groups</h1>
          <p className="mt-2 text-sm text-slate-600">Create, join, edit, and settle team expenses.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild>
            <Link href="/create/">
              <PlusCircle className="h-4 w-4" />
              Create team
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/join/">Join team</Link>
          </Button>
        </div>
      </section>

      {payload.teams.length ? (
        <section className="grid gap-4 xl:grid-cols-2">
          {payload.teams.map((team) => (
            <Card key={team.teamCode}>
              <CardHeader className="flex flex-row items-start gap-3">
                {team.pictureUrl ? (
                  <Image src={team.pictureUrl} alt="" width={48} height={48} className="h-12 w-12 rounded-md object-cover" />
                ) : (
                  <span className="flex h-12 w-12 items-center justify-center rounded-md bg-slate-100 text-slate-500">
                    <Users className="h-5 w-5" />
                  </span>
                )}
                <div className="min-w-0 flex-1">
                  <h2 className="truncate text-lg font-semibold text-slate-950">{team.name}</h2>
                  <p className="mt-1 text-sm text-slate-500">
                    Code {team.teamCode} · {team.membersCount} members
                  </p>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                <p className="text-sm text-slate-600">{team.description}</p>
                <div className="flex flex-wrap gap-2">
                  <Button asChild variant="secondary" size="sm">
                    <Link href={`/tracker/team-details/${team.teamCode}/`}>Open</Link>
                  </Button>
                  <Button asChild variant="secondary" size="sm">
                    <Link href={`/team/edit/${team.teamCode}/`}>
                      <Edit className="h-4 w-4" />
                      Edit
                    </Link>
                  </Button>
                  <Button asChild variant="danger" size="sm">
                    <Link href={`/team/delete/${team.teamCode}/`}>
                      <Trash2 className="h-4 w-4" />
                      Delete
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
            <Users className="h-8 w-8 text-slate-400" />
            <p className="text-sm text-slate-500">You are not in any teams yet.</p>
            <Button asChild>
              <Link href="/create/">Create team</Link>
            </Button>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
