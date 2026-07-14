import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowDownRight, ArrowUpRight, Check, PlusCircle, UserMinus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getTeamDetails } from "@/lib/django/bootstrap";
import { formatTranslation, translate } from "@/lib/i18n";
import { money, shortDate } from "@/lib/xpense-format";
import { confirmSettlementAction, settleTeamAction } from "@/app/(app)/team/team-actions";
import { SettlementForm } from "@/app/(app)/tracker/settlement-form";

type TeamDetailsPageProps = {
  params: Promise<{ teamCode: string }>;
  searchParams: Promise<{ focus?: string }>;
};

export default async function TeamDetailsPage({ params, searchParams }: TeamDetailsPageProps) {
  const [{ teamCode }, query] = await Promise.all([params, searchParams]);
  const [payload, bootstrap] = await Promise.all([getTeamDetails(teamCode, query.focus), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  const settlementAction = settleTeamAction.bind(null, teamCode);
  const teammates = payload.team.members.filter((member) => member.id !== bootstrap.user.id);
  const translations = bootstrap.translations;
  const language = bootstrap.user.language;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-700">{t("team", "Team")}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{payload.team.name}</h1>
          <p className="mt-2 text-sm text-slate-600">
            {formatTranslation(translations, "team_code_and_members", "Code {code} · {count} members", {
              code: payload.team.teamCode,
              count: payload.team.members.length,
            })}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild>
            <Link href={`/tracker/add-transaction/?team=${payload.team.id}`}>
              <PlusCircle className="h-4 w-4" />
              {t("add_expense", "Add expense")}
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/team/list/">{t("teams", "Teams")}</Link>
          </Button>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">{t("team_you_owe", "You owe")}</p>
          </CardHeader>
          <CardContent>
            <strong className="text-3xl font-semibold text-rose-700">{money(payload.totalYouOwe, language)}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">{t("team_owed_to_you", "Owed to you")}</p>
          </CardHeader>
          <CardContent>
            <strong className="text-3xl font-semibold text-emerald-700">{money(payload.totalOwesYou, language)}</strong>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <p className="text-sm font-medium text-slate-500">{t("team_open_splits", "Open splits")}</p>
          </CardHeader>
          <CardContent>
            <strong className="text-3xl font-semibold text-slate-950">{payload.splitRecords.length}</strong>
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">{t("team_member_balances", "Member balances")}</h2>
            </CardHeader>
            <CardContent className="divide-y divide-slate-100 p-0">
              {payload.memberRelations.length ? (
                payload.memberRelations.map((relation) => (
                  <div key={relation.member.id} className="grid gap-3 px-5 py-4 sm:grid-cols-[1fr_auto_auto] sm:items-center">
                    <div>
                      <p className="font-medium text-slate-950">{relation.member.username}</p>
                      <p className="text-sm text-slate-500">{relation.member.email}</p>
                    </div>
                    <span className="inline-flex items-center gap-1 text-sm text-rose-700">
                      <ArrowDownRight className="h-4 w-4" />
                      {money(relation.youOwe, language)}
                    </span>
                    <span className="inline-flex items-center gap-1 text-sm text-emerald-700">
                      <ArrowUpRight className="h-4 w-4" />
                      {money(relation.owesYou, language)}
                    </span>
                  </div>
                ))
              ) : (
                <p className="px-5 py-8 text-sm text-slate-500">{t("team_no_member_balances", "No balances with other members yet.")}</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">{t("team_shared_expenses", "Shared expenses")}</h2>
            </CardHeader>
            <CardContent className="divide-y divide-slate-100 p-0">
              {payload.splitRecords.length ? (
                payload.splitRecords.map((record) => (
                  <article key={record.anchor} id={record.anchor} className="px-5 py-4">
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                      <div>
                        <h3 className="font-semibold text-slate-950">{record.transaction.description}</h3>
                        <p className="text-sm text-slate-500">
                          {formatTranslation(translations, "team_paid_by_on", "Paid by {user} · {date}", {
                            user: record.payerUsername,
                            date: shortDate(record.transaction.date, language),
                          })}
                        </p>
                      </div>
                      <strong>{money(record.totalAmount, language)}</strong>
                    </div>
                    {record.lines.length ? (
                      <div className="mt-3 grid gap-2 text-sm text-slate-600">
                        {record.lines.map((line) => (
                          <p key={`${record.anchor}-${line.debtor}-${line.creditor}`}>
                            {formatTranslation(translations, "team_owes_line", "{debtor} owes {creditor} {amount}", {
                              debtor: line.debtor,
                              creditor: line.creditor,
                              amount: money(line.amount, language),
                            })}
                          </p>
                        ))}
                      </div>
                    ) : null}
                  </article>
                ))
              ) : (
                <p className="px-5 py-8 text-sm text-slate-500">{t("team_no_shared_expenses", "No shared expenses yet.")}</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">{t("team_settlement_history", "Settlement history")}</h2>
            </CardHeader>
            <CardContent className="divide-y divide-slate-100 p-0">
              {payload.settlementHistory.length ? (
                payload.settlementHistory.map((settlement) => {
                  const confirmAction = confirmSettlementAction.bind(null, teamCode, settlement.id);
                  return (
                    <article key={settlement.id} id={settlement.anchor} className="grid gap-3 px-5 py-4 sm:grid-cols-[1fr_auto] sm:items-center">
                      <div>
                        <p className="font-medium text-slate-950">
                          {formatTranslation(translations, "team_settlement_paid_line", "{from} paid {to}", {
                            from: settlement.fromUser.username,
                            to: settlement.toUser.username,
                          })}
                        </p>
                        <p className="text-sm text-slate-500">
                          {money(settlement.amount, language)} · {settlement.status === "confirmed" ? t("confirmed", "Confirmed") : t("pending", "Pending")} · {shortDate(settlement.createdAt, language)}
                        </p>
                      </div>
                      {settlement.canConfirm ? (
                        <form action={confirmAction}>
                          <Button size="sm">
                            <Check className="h-4 w-4" />
                            {t("confirm", "Confirm")}
                          </Button>
                        </form>
                      ) : null}
                    </article>
                  );
                })
              ) : (
                <p className="px-5 py-8 text-sm text-slate-500">{t("team_no_settlement_history", "No settlement history yet.")}</p>
              )}
            </CardContent>
          </Card>
        </div>

        <aside className="space-y-4">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">{t("team_record_payment", "Record payment")}</h2>
            </CardHeader>
            <CardContent>
              <SettlementForm action={settlementAction} members={teammates} outgoing={payload.myOutgoingSettlements} translations={translations} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">{t("members", "Members")}</h2>
            </CardHeader>
            <CardContent className="space-y-3">
              {payload.team.members.map((member) => (
                <div key={member.id} className="flex items-center justify-between gap-3 rounded-md border border-slate-200 px-3 py-2">
                  <span className="min-w-0 truncate text-sm font-medium text-slate-700">{member.username}</span>
                  <Link
                    href={`/team/remove/${teamCode}/${member.id}/`}
                    className="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-rose-50 hover:text-rose-700"
                    aria-label={formatTranslation(translations, "remove_member_aria", "Remove {user}", { user: member.username })}
                  >
                    <UserMinus className="h-4 w-4" />
                  </Link>
                </div>
              ))}
            </CardContent>
          </Card>
        </aside>
      </section>
    </div>
  );
}
