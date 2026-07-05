import Link from "next/link";
import { redirect } from "next/navigation";
import { LoginForm } from "@/app/login-form";
import { getBootstrap } from "@/lib/django/bootstrap";

export default async function LoginPage() {
  const bootstrap = await getBootstrap();
  if (bootstrap) {
    redirect("/tracker/dashboard/");
  }

  return (
    <main className="grid min-h-screen grid-cols-1 bg-slate-50 lg:grid-cols-[minmax(420px,520px)_1fr]">
      <section className="flex min-h-screen flex-col justify-center px-6 py-10 sm:px-10">
        <div className="mx-auto w-full max-w-sm">
          <div className="mb-8 flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-md bg-emerald-600 text-sm font-bold text-white">
              XP
            </span>
            <div>
              <h1 className="text-xl font-semibold text-slate-950">XPense</h1>
              <p className="text-sm text-slate-500">Finance workspace</p>
            </div>
          </div>
          <LoginForm />
          <p className="mt-6 text-sm text-slate-600">
            New here?{" "}
            <Link href="/register/" className="font-medium text-emerald-700 hover:text-emerald-800">
              Create an account
            </Link>
          </p>
        </div>
      </section>
      <section className="hidden min-h-screen border-l border-slate-200 bg-white p-10 lg:flex lg:flex-col lg:justify-between">
        <div className="grid grid-cols-3 gap-3">
          {["Balance", "Teams", "Company", "Goals", "Documents", "Reports"].map((item) => (
            <div key={item} className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm font-medium">
              {item}
            </div>
          ))}
        </div>
        <div>
          <p className="max-w-2xl text-4xl font-semibold leading-tight text-slate-950">
            A faster interface for the finance flows already running in Django.
          </p>
          <p className="mt-4 max-w-xl text-base text-slate-600">
            The new UI is deployed separately and keeps the existing backend as the secure source of truth.
          </p>
        </div>
      </section>
    </main>
  );
}
