import {
  Bell,
  Building2,
  ChartNoAxesCombined,
  LayoutDashboard,
  PlusCircle,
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
  { href: "/tracker/company/", label: "Company", icon: LayoutDashboard },
  { href: "/tracker/company/records/", label: "Records", icon: ReceiptText },
  { href: "/tracker/company/documents/", label: "Documents", icon: PlusCircle },
  { href: "/tracker/company/scheduled/", label: "Scheduled", icon: Bell },
  { href: "/tracker/company/settings/taxes/", label: "Settings", icon: Settings },
];
