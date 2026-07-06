import { CompanyUtilityPage } from "@/app/(app)/tracker/company/company-utility-page";

export default function CompanyActivitiesPage() {
  return (
    <CompanyUtilityPage
      eyebrow="Company"
      title="Activities"
      description="Operational follow-ups are generated from company records, documents, and tax obligations."
      actions={[
        { href: "/tracker/company/records/", label: "Records" },
        { href: "/tracker/company/documents/", label: "Documents" },
        { href: "/tracker/company/obligations/", label: "Tax obligations" },
      ]}
    />
  );
}
