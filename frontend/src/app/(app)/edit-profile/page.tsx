import { redirect } from "next/navigation";
import Link from "next/link";
import { Building2, Check, PlusCircle, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap, getProfile } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { respondCompanyInvitationAction, updateProfileAction } from "@/app/(app)/account-actions";
import { ProfileForm } from "@/app/(app)/profile-form";

export default async function EditProfilePage() {
  const [profile, bootstrap] = await Promise.all([getProfile(), getBootstrap()]);
  if (!profile) {
    redirect("/");
  }
  const translations = bootstrap?.translations;
  const invitations = profile.companyInvitations || [];

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{translate(translations, "account", "Account")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
          {translate(translations, "edit_profile", "Edit profile")}
        </h1>
      </section>
      {invitations.length ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {translate(translations, "company_pending_requests", "Company access requests")}
            </h2>
            <p className="text-sm text-slate-500">
              {translate(translations, "company_pending_requests_help", "Accept only requests you recognize. Declining keeps the company out of your account.")}
            </p>
          </CardHeader>
          <CardContent className="space-y-3">
            {invitations.map((invitation) => {
              const acceptAction = respondCompanyInvitationAction.bind(null, invitation.id, "accept");
              const declineAction = respondCompanyInvitationAction.bind(null, invitation.id, "decline");
              return (
                <article key={invitation.id} className="grid gap-3 rounded-md border border-slate-200 p-4 sm:grid-cols-[auto_1fr_auto] sm:items-center">
                  <span className="flex h-10 w-10 items-center justify-center rounded-md bg-emerald-50 text-emerald-700">
                    <Building2 className="h-5 w-5" />
                  </span>
                  <div className="min-w-0">
                    <h3 className="truncate text-sm font-semibold text-slate-950">{invitation.profileName}</h3>
                    <p className="mt-1 text-xs text-slate-500">
                      {translate(translations, "company_invited_by", "Invited by")} {invitation.invitedByUsername || "XPense"} · {invitation.accessRoleLabel}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <form action={acceptAction}>
                      <Button size="sm" title={translate(translations, "company_accept_request_help", "Accept and create company access for your account.")}>
                        <Check className="h-4 w-4" />
                        {translate(translations, "accept", "Accept")}
                      </Button>
                    </form>
                    <form action={declineAction}>
                      <Button size="sm" variant="secondary" title={translate(translations, "company_decline_request_help", "Decline this company access request.")}>
                        <XCircle className="h-4 w-4" />
                        {translate(translations, "deny", "Deny")}
                      </Button>
                    </form>
                  </div>
                </article>
              );
            })}
          </CardContent>
        </Card>
      ) : null}
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{profile.user.username}</h2>
        </CardHeader>
        <CardContent>
          <ProfileForm action={updateProfileAction} profile={profile} translations={translations} />
        </CardContent>
      </Card>
      <Card>
        <CardHeader><h2 className="text-lg font-semibold text-slate-950">{translate(translations, "company", "Company")}</h2></CardHeader>
        <CardContent>
          <Button asChild variant="secondary">
            <Link href="/tracker/company/create/">
              <PlusCircle className="h-4 w-4" />
              {translate(translations, "company_create_new", "Create company")}
            </Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
