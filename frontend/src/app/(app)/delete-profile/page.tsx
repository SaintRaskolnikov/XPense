import Link from "next/link";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { deleteProfileAction } from "@/app/(app)/account-actions";

export default function DeleteProfilePage() {
  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section>
        <p className="text-sm font-medium text-rose-700">Account</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-normal text-slate-950">Delete profile</h1>
      </section>
      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold text-slate-950">Confirm account deletion</h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-600">This permanently deletes your XPense user account.</p>
          <form action={deleteProfileAction} className="flex flex-wrap gap-2">
            <Button variant="danger">
              <Trash2 className="h-4 w-4" />
              Delete account
            </Button>
            <Button asChild variant="secondary">
              <Link href="/tracker/dashboard/">Cancel</Link>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
