import { CompanyUtilityPage } from "@/app/(app)/tracker/company/company-utility-page";

export default function CompanyBankReconciliationPage() {
  return (
    <CompanyUtilityPage
      eyebrow="Company"
      title="Bank reconciliation"
      description="Match bank movement context against company records and bank accounts."
      actions={[
        { href: "/tracker/company/bank-accounts/", label: "Bank accounts" },
        { href: "/tracker/company/records/", label: "Records" },
      ]}
    />
  );
}
