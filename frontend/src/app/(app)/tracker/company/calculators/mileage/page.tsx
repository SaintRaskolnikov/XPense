import { CompanyUtilityPage } from "@/app/(app)/tracker/company/company-utility-page";

export default function CompanyMileageCalculatorPage() {
  return (
    <CompanyUtilityPage
      eyebrow="Company calculators"
      title="Mileage"
      description="Mileage data depends on employees, vehicles, bank accounts, and fiscal rates."
      actions={[
        { href: "/tracker/company/employees/", label: "Employees" },
        { href: "/tracker/company/vehicles/", label: "Vehicles" },
        { href: "/tracker/company/settings/taxes/", label: "Fiscal rates" },
        { href: "/tracker/company/records/add/", label: "Create mileage record" },
      ]}
    />
  );
}
