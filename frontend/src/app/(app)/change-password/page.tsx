import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { changePasswordAction } from "@/app/(app)/account-actions";
import { PasswordForm } from "@/app/(app)/password-form";

export default function ChangePasswordPage() {
  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Account</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Change password</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Password</h2>
        </CardHeader>
        <CardContent>
          <PasswordForm action={changePasswordAction} />
        </CardContent>
      </Card>
    </div>
  );
}
