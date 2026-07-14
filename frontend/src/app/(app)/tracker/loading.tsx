import { LoadingPanel } from "@/components/app-shell/loading-panel";

export default function TrackerLoading() {
  return (
    <LoadingPanel
      label="Loading tracker..."
      detail="Fetching your current personal finance data."
    />
  );
}
