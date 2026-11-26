import { redirect } from "next/navigation";
import { AppShell } from "@/components/app-shell/app-shell";
import { getBootstrap } from "@/lib/django/bootstrap";

export default async function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  const bootstrap = await getBootstrap();
  if (!bootstrap) {
    redirect("/");
  }

  return (
    <AppShell
      bootstrap={{
        user: bootstrap.user,
        notifications: bootstrap.notifications,
        companyAccess: bootstrap.companyAccess,
        companies: bootstrap.companies,
        translations: bootstrap.translations,
      }}
    >
      {children}
    </AppShell>
  );
}
