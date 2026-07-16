import { notFound, redirect } from "next/navigation";
import { getBootstrap, getPersonalProject } from "@/lib/django/bootstrap";
import { ProjectDetailClient } from "@/components/projects/project-workspace";

export default async function PersonalProjectDetailPage({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params;
  const [payload, bootstrap] = await Promise.all([getPersonalProject(projectId), getBootstrap()]);
  if (!payload || !bootstrap) {
    redirect("/");
  }
  if (!payload.project) {
    notFound();
  }
  return <ProjectDetailClient scope="personal" project={payload.project} translations={bootstrap.translations} />;
}
