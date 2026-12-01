"use client";

import { useActionState } from "react";
import { Button } from "@/components/ui/button";
import { initialMutationState, type MutationState } from "@/lib/django/mutation-state";
import { translate, type TranslationMap } from "@/lib/i18n";

export function CompanyDismissDeadlineAlert({ action, translations, title }: {
  action: (state: MutationState) => Promise<MutationState>;
  translations?: TranslationMap;
  title: string;
}) {
  const [state, formAction, pending] = useActionState(action, initialMutationState);
  const label = translate(translations, "company_dismiss_deadline_alert", "Dismiss alert");
  return <form action={formAction} className="shrink-0">
    <Button size="sm" variant="secondary" disabled={pending} aria-label={`${label}: ${title}`}>
      {label}
    </Button>
    {state.status === "error" ? <p role="alert" className="mt-1 text-xs text-rose-700">{state.message}</p> : null}
  </form>;
}
