import { CompanyUtilityPage } from "@/app/(app)/tracker/company/company-utility-page";

export default function CompanyReceiptScanPage() {
  return (
    <CompanyUtilityPage
      eyebrow="Company records"
      title="Receipt scan"
      description="Receipt QR parsing stays tied to Django validation and record creation."
      actions={[
        { href: "/tracker/company/records/add/", label: "Add record manually" },
        { href: "/tracker/company/documents/add/", label: "Upload document" },
      ]}
    />
  );
}
