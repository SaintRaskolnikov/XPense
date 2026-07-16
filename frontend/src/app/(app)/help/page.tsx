import { redirect } from "next/navigation";
import { getBootstrap } from "@/lib/django/bootstrap";
import { HelpCenter } from "./help-center";

export default async function HelpPage() {
  const bootstrap = await getBootstrap();
  if (!bootstrap) {
    redirect("/");
  }

  return <HelpCenter translations={bootstrap.translations} />;
}
