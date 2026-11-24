"use client";

import { useActionState, useState } from "react";
import { Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { translate, type TranslationMap } from "@/lib/i18n";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import type { ProfilePayload } from "@/types/xpense";

type ProfileFormProps = {
  action: (previousState: MutationState, formData: FormData) => Promise<MutationState>;
  profile: ProfilePayload;
  translations?: TranslationMap;
};

export function ProfileForm({ action, profile, translations }: ProfileFormProps) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const [nif, setNif] = useState(profile.user.nif);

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
          <span className="text-sm font-medium text-slate-700">{translate(translations, "username", "Username")}</span>
          <Input name="username" defaultValue={profile.user.username} required title={translate(translations, "tooltip_profile_username", "The username used to sign in and identify your own records.")} />
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{translate(translations, "email_address", "Email")}</span>
          <Input name="email" type="email" defaultValue={profile.user.email} required title={translate(translations, "tooltip_profile_email", "Used for account recovery and company access requests.")} />
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{translate(translations, "user_nif", "Tax ID (optional)")}</span>
          <Input name="nif" value={nif} onChange={(event) => setNif(event.target.value)} maxLength={16} aria-invalid={Boolean(state.fieldErrors?.nif)} />
          {state.fieldErrors?.nif ? <span className="block text-sm text-rose-700" role="alert">{state.fieldErrors.nif.join(" ")}</span> : null}
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">{translate(translations, "language", "Language")}</span>
          <select
            name="language"
            defaultValue={profile.user.language}
            title={translate(translations, "tooltip_profile_language", "Changes labels and helper text across the app where translations are available.")}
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
            <span className="text-sm font-medium text-slate-700">{translate(translations, "profile_picture", "Picture")}</span>
            <select
              name="selected_profile_picture"
              defaultValue={profile.user.profilePictureUrl || ""}
              title={translate(translations, "tooltip_profile_picture", "Choose the avatar shown in navigation and shared team spaces.")}
              className="h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
            >
              <option value="">{translate(translations, "default_profile_picture", "Default picture")}</option>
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
        {pending ? translate(translations, "saving", "Saving") : translate(translations, "save", "Save profile")}
      </Button>
    </form>
  );
}
