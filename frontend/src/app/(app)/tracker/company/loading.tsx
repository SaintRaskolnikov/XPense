import { LoadingPanel } from "@/components/app-shell/loading-panel";

export default function CompanyLoading() {
  return (
    <LoadingPanel
      label="Loading company workspace..."
      detail="Checking records, documents, obligations and permissions."
    />
  );
}
