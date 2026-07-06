import { CompanyUtilityPage } from "@/app/(app)/tracker/company/company-utility-page";

export default function CompanyExpenseAnalysisPage() {
  return (
    <CompanyUtilityPage
      eyebrow="Company reports"
      title="Expense analysis"
      description="Review company outflows by record type, service kind, category, entity, and worker."
      actions={[
        { href: "/tracker/company/records/", label: "Open records" },
        { href: "/tracker/company/expense-rules/", label: "Expense rules" },
        { href: "/tracker/company/export/2026/7/", label: "Monthly export" },
      ]}
    />
  );
}
