import Link from "next/link";
import { redirect } from "next/navigation";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getBootstrap } from "@/lib/django/bootstrap";
import { translate } from "@/lib/i18n";
import { deleteProfileAction } from "@/app/(app)/account-actions";

export default async function DeleteProfilePage() {
  const bootstrap = await getBootstrap();
  if (!bootstrap) {
    redirect("/");
  }
  const translations = bootstrap.translations;
  const t = (key: string, fallback: string) => translate(translations, key, fallback);

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">{t("account", "Account")}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">{t("delete_profile", "Delete profile")}</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{t("confirm_account_deletion", "Confirm account deletion")}</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-600">{t("delete_profile_help", "This permanently deletes your XPense user account.")}</p>
          <form action={deleteProfileAction} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <Trash2 className="h-4 w-4" />
              {t("delete_account", "Delete account")}
            </Button>
            <Button asChild variant="secondary">
              <Link href="/tracker/dashboard/">{t("cancel", "Cancel")}</Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
