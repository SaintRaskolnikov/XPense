"use client";

import { useActionState } from "react";
import { Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import type { ProfilePayload } from "@/types/xpense";

type ProfileFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  profile: ProfilePayload;
};

export function ProfileForm({ action, profile }: ProfileFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);

  return (
    <form action={formAction} className="space-y-5">
      {state.status === "error" ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {state.message}
        </div>
      ) : null}
      {state.status === "success" ? (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
          {state.message}
        </div>
      ) : null}
      <div className="grid gap-4 md:grid-cols-2">
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Username</span>
          <Input name="username" defaultValue={profile.user.username} required />
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Email</span>
          <Input name="email" type="email" defaultValue={profile.user.email} required />
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">Language</span>
          <select
            name="language"
            defaultValue={profile.user.language}
            className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
          >
            {profile.languageChoices.map((choice) => (
              <option key={choice.code} value={choice.code}>
                {choice.label}
              </option>
            ))}
          </select>
        </label>
        {profile.profilePictureChoices.length ? (
          <label className="space-y-1.5">
            <span className="text-sm font-medium text-slate-700">Picture</span>
            <select
              name="selected_profile_picture"
              defaultValue={profile.user.profilePictureUrl || ""}
              className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
            >
              <option value="">Default picture</option>
              {profile.profilePictureChoices.map((url) => (
                <option key={url} value={url}>
                  {url.split("/").pop()}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>
      <Button disabled={pending}>
        <Save className="h-4 w-4" />
        {pending ? "Saving" : "Save profile"}
      </Button>
    </form>
  );
}
