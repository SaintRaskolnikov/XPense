import { redirect } from "next/navigation";
import { getBootstrap, getPersonalProjects } from "@/lib/django/bootstrap";
import { ProjectListClient } from "@/components/projects/project-workspace";

export default async function PersonalProjectsPage() {
  const [payload, bootstrap] = await Promise.all([getPersonalProjects(), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  return <ProjectListClient scope="personal" projects={payload.projects} translations={bootstrap.translations} />;
}
