import {
  Bell,
  Calculator,
  Building2,
  ChartNoAxesCombined,
  FileText,
  Landmark,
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
  { href: "/tracker/dashboard/", label: "Dashboard", labelKey: "dashboard", tooltipKey: "tooltip_personal_dashboard", icon: LayoutDashboard },
  { href: "/tracker/add-transaction/", label: "Add", labelKey: "add_transaction", tooltipKey: "tooltip_personal_add_transaction", icon: PlusCircle },
  { href: "/tracker/subscriptions/", label: "Subscriptions", labelKey: "view_subscriptions", tooltipKey: "tooltip_personal_subscriptions", icon: ReceiptText },
  { href: "/tracker/goals-progress/", label: "Goals", labelKey: "view_goals", tooltipKey: "tooltip_personal_goals", icon: Target },
  { href: "/team/list/", label: "Teams", labelKey: "teams_button", tooltipKey: "tooltip_personal_teams", icon: Users },
  { href: "/tracker/notifications/", label: "Notifications", labelKey: "notifications", tooltipKey: "tooltip_personal_notifications", icon: Bell },
  { href: "/tracker/integrated-position/", label: "Position", labelKey: "my_position", tooltipKey: "tooltip_personal_position", icon: ChartNoAxesCombined },
  { href: "/tracker/company/", label: "Company", labelKey: "company", tooltipKey: "tooltip_company_workspace", icon: Building2 },
];

export const companyNavItems = [
  { href: "/tracker/company/", label: "Dashboard", labelKey: "dashboard", tooltipKey: "tooltip_company_dashboard", icon: LayoutDashboard },
  { href: "/tracker/company/records/", label: "Records", labelKey: "company_tabs_records", tooltipKey: "tooltip_company_add_record", icon: ReceiptText },
  { href: "/tracker/company/records/scan/", label: "Scan", labelKey: "company_qr_scan_short", tooltipKey: "tooltip_company_scan", icon: QrCode },
  { href: "/tracker/company/documents/", label: "Documents", labelKey: "company_documents", tooltipKey: "tooltip_company_add_document", icon: FileText },
  { href: "/tracker/company/bank-reconciliation/", label: "Reconcile", labelKey: "company_reconciliation", tooltipKey: "tooltip_company_reconcile", icon: Scale },
  { href: "/tracker/company/scheduled/", label: "Scheduled", labelKey: "company_scheduled", tooltipKey: "tooltip_company_scheduled", icon: Bell },
  { href: "/tracker/company/reports/expenses/", label: "Reports", labelKey: "company_reports", tooltipKey: "tooltip_company_reports", icon: ChartNoAxesCombined },
  { href: "/tracker/company/calculators/fiscal/", label: "Taxes", labelKey: "company_fiscal_calculator", tooltipKey: "tooltip_company_fiscal_calculator", icon: Landmark },
  { href: "/tracker/company/calculators/mileage/", label: "Mileage", labelKey: "company_mileage_title", tooltipKey: "tooltip_company_mileage", icon: Calculator },
  { href: "/tracker/company/calculators/payroll/", label: "Payroll", labelKey: "company_payroll", tooltipKey: "tooltip_company_payroll", icon: PlusCircle },
  { href: "/tracker/company/settings/taxes/", label: "Settings", labelKey: "company_settings", tooltipKey: "tooltip_company_taxes", icon: Settings },
  { href: "/tracker/dashboard/", label: "Personal", labelKey: "personal_finance", tooltipKey: "tooltip_company_exit", icon: Building2 },
];

export const accountNavItems = [
  { href: "/edit-profile/", label: "Profile", labelKey: "my_profile", tooltipKey: "tooltip_account_profile", icon: Settings },
  { href: "/change-password/", label: "Password", labelKey: "change_password", tooltipKey: "tooltip_account_password", icon: Settings },
];
