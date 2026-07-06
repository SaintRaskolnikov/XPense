import { redirect } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { getProfile } from "@/lib/django/bootstrap";
import { updateProfileAction } from "@/app/(app)/account-actions";
import { ProfileForm } from "@/app/(app)/profile-form";

export default async function EditProfilePage() {
  const profile = await getProfile();
  if (!profile) {
    redirect("/");
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">Account</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Edit profile</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">{profile.user.username}</h2>
        </CardHeader>
        <CardContent>
          <ProfileForm action={updateProfileAction} profile={profile} />
        </CardContent>
      </Card>
    </div>
  );
}
