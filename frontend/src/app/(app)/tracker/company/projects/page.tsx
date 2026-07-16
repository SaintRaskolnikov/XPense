import { redirect } from "next/navigation";
import { getBootstrap, getCompanyProjects } from "@/lib/django/bootstrap";
import { ProjectListClient } from "@/components/projects/project-workspace";

export default async function CompanyProjectsPage() {
  const [payload, bootstrap] = await Promise.all([getCompanyProjects(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/tracker/company/");
  }
  return <ProjectListClient scope="company" projects={payload.projects} translations={bootstrap.translations} />;
}
