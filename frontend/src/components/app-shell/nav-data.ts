import {
  Bell,
  Calculator,
  Building2,
  ChartNoAxesCombined,
  FileText,
  LayoutDashboard,
  PlusCircle,
  QrCode,
  Scale,
  ReceiptText,
  Settings,
  Target,
  Users,
} from "lucide-react";

export const personalNavItems = [
  { href: "/tracker/dashboard/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/tracker/add-transaction/", label: "Add", icon: PlusCircle },
  { href: "/tracker/subscriptions/", label: "Subscriptions", icon: ReceiptText },
  { href: "/tracker/goals-progress/", label: "Goals", icon: Target },
  { href: "/team/list/", label: "Teams", icon: Users },
  { href: "/tracker/notifications/", label: "Notifications", icon: Bell },
  { href: "/tracker/integrated-position/", label: "Position", icon: ChartNoAxesCombined },
  { href: "/tracker/company/", label: "Company", icon: Building2 },
];

export const companyNavItems = [
  { href: "/tracker/company/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/tracker/company/records/", label: "Records", icon: ReceiptText },
  { href: "/tracker/company/records/scan/", label: "Scan", icon: QrCode },
  { href: "/tracker/company/documents/", label: "Documents", icon: FileText },
  { href: "/tracker/company/bank-reconciliation/", label: "Reconcile", icon: Scale },
  { href: "/tracker/company/scheduled/", label: "Scheduled", icon: Bell },
  { href: "/tracker/company/reports/expenses/", label: "Reports", icon: ChartNoAxesCombined },
  { href: "/tracker/company/calculators/mileage/", label: "Mileage", icon: Calculator },
  { href: "/tracker/company/calculators/payroll/", label: "Payroll", icon: PlusCircle },
  { href: "/tracker/company/settings/taxes/", label: "Settings", icon: Settings },
  { href: "/tracker/dashboard/", label: "Personal", icon: Building2 },
];

export const accountNavItems = [
  { href: "/edit-profile/", label: "Profile", icon: Settings },
  { href: "/change-password/", label: "Password", icon: Settings },
];
