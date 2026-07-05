import Link from "next/link";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-6">
      <section className="max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-950">Page not found</h1>
        <p className="mt-2 text-sm text-slate-600">This route is not available in the new interface.</p>
        <Button asChild className="mt-5">
          <Link href="/tracker/dashboard/">Go to dashboard</Link>
        </Button>
      </section>
    </main>
  );
}
