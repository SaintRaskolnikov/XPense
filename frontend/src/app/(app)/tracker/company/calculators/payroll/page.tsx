import { CompanyUtilityPage } from "@/app/(app)/tracker/company/company-utility-page";

export default function CompanyPayrollCalculatorPage() {
  return (
    <CompanyUtilityPage
      eyebrow="Company calculators"
      title="Payroll"
      description="Payroll calculations use employee records, bank accounts, and fiscal payroll defaults."
      actions={[
        { href: "/tracker/company/employees/", label: "Employees" },
        { href: "/tracker/company/bank-accounts/", label: "Bank accounts" },
        { href: "/tracker/company/settings/taxes/", label: "Fiscal rates" },
        { href: "/tracker/company/records/add/", label: "Create payroll record" },
      ]}
    />
  );
}
