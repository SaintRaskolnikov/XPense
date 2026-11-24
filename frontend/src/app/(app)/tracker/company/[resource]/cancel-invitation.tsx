"use client";

import { useActionState } from "react";
import { Button } from "@/components/ui/button";
import { initialMutationState } from "@/lib/django/mutation-state";
import { cancelCompanyInvitationAction } from "../company-actions";

export function CancelInvitation({ id, label }: { id: number; label: string }) {
  const [state, action, pending] = useActionState(cancelCompanyInvitationAction.bind(null, id), initialMutationState);
  return (
    <form action={action}>
      <Button variant="secondary" size="sm" disabled={pending}>{label}</Button>
      {state.status === "error" ? <p role="alert" className="text-sm text-rose-700">{state.message}</p> : null}
    </form>
  );
}
