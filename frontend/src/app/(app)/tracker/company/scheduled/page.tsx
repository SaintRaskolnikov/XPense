import { CompanyUtilityPage } from "@/app/(app)/tracker/company/company-utility-page";

export default function CompanyScheduledPage() {
  return (
    <CompanyUtilityPage
      eyebrow="Company"
      title="Scheduled transactions"
      description="Review and maintain recurring or scheduled company records."
      actions={[
        { href: "/tracker/company/records/", label: "Open records" },
        { href: "/tracker/company/records/add/", label: "Add scheduled record" },
      ]}
    />
  );
}
