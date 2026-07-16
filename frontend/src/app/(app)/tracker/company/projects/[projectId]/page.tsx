import { notFound, redirect } from "next/navigation";
import { getBootstrap, getCompanyProject } from "@/lib/django/bootstrap";
import { ProjectDetailClient } from "@/components/projects/project-workspace";

export default async function CompanyProjectDetailPage({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params;
  const [payload, bootstrap] = await Promise.all([getCompanyProject(projectId), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/tracker/company/");
  }
  if (!payload.project) {
    notFound();
  }
  return <ProjectDetailClient scope="company" project={payload.project} translations={bootstrap.translations} />;
}
