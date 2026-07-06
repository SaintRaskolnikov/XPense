import { CompanyUtilityPage } from "@/app/(app)/tracker/company/company-utility-page";

export default function CompanySeedObligationsPage() {
  return (
    <CompanyUtilityPage
      eyebrow="Company obligations"
      title="Seed obligations"
      description="Create tax obligation templates from the company fiscal profile."
      actions={[
        { href: "/tracker/company/obligations/", label: "Tax obligations" },
        { href: "/tracker/company/obligations/add/", label: "Add obligation" },
        { href: "/tracker/company/settings/taxes/", label: "Fiscal settings" },
      ]}
    />
  );
}
