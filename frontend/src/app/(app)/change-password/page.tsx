import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { changePasswordAction } from "@/app/(app)/account-actions";
import { PasswordForm } from "@/app/(app)/password-form";

export default async function ChangePasswordPage() {
  const bootstrap = await getBootstrap();
  if (!bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">{translate(translations, "account", "Account")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">
          {translate(translations, "change_password", "Change password")}
        </h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{translate(translations, "password", "Password")}</h2>
        </CardHeader>
        <CardContent>
          <PasswordForm action={changePasswordAction} translations={translations} />
        </CardContent>
      </Card>
    </div>
  );
}
