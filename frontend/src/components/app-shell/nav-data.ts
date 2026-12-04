import {
  Bell,
  Calculator,
  ArrowLeftRight,
  Building2,
  Car,
  ChartNoAxesCombined,
  Clock3,
  CircleHelp,
  FileText,
  FolderKanban,
  Landmark,
  LayoutDashboard,
  PlusCircle,
  PiggyBank,
  QrCode,
  Scale,
  ReceiptText,
  Settings,
  Target,
  Users,
  Wrench,
  BriefcaseBusiness,
  CircleDollarSign,
  FilePlus2,
  ListChecks,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

export type AppNavItem = {
  href: string;
  label: string;
  labelKey?: string;
  tooltipKey?: string;
  icon: LucideIcon;
  children?: AppNavItem[];
};

export type AppNavGroup = {
  id: string;
  label: string;
  labelKey: string;
  defaultOpen?: boolean;
  items: AppNavItem[];
};

export const personalNavItems: AppNavItem[] = [
  { href: "/tracker/dashboard/", label: "Dashboard", labelKey: "dashboard", tooltipKey: "tooltip_personal_dashboard", icon: LayoutDashboard },
  { href: "/tracker/add-transaction/", label: "Add", labelKey: "add_transaction", tooltipKey: "tooltip_personal_add_transaction", icon: PlusCircle },
  { href: "/tracker/bank-statement/", label: "Bank statement", labelKey: "personal_bank_statement", tooltipKey: "tooltip_personal_bank_statement", icon: Landmark },
  { href: "/tracker/subscriptions/", label: "Subscriptions", labelKey: "view_subscriptions", tooltipKey: "tooltip_personal_subscriptions", icon: ReceiptText },
  { href: "/tracker/goals-progress/", label: "Goals", labelKey: "view_goals", tooltipKey: "tooltip_personal_goals", icon: Target },
  { href: "/tracker/investments/", label: "Investments", labelKey: "investments", tooltipKey: "tooltip_personal_investments", icon: PiggyBank },
  { href: "/team/list/", label: "Teams", labelKey: "teams_button", tooltipKey: "tooltip_personal_teams", icon: Users },
  { href: "/tracker/notifications/", label: "Notifications", labelKey: "notifications", tooltipKey: "tooltip_personal_notifications", icon: Bell },
  { href: "/tracker/integrated-position/", label: "Position", labelKey: "my_position", tooltipKey: "tooltip_personal_position", icon: ChartNoAxesCombined },
  { href: "/tracker/projects/", label: "Projects", labelKey: "projects", tooltipKey: "tooltip_projects", icon: FolderKanban },
  { href: "/tracker/company/", label: "Company", labelKey: "company", tooltipKey: "tooltip_company_workspace", icon: Building2 },
];

export const companyPrimaryNavItems: AppNavItem[] = [
  { href: "/tracker/company/", label: "Dashboard", labelKey: "dashboard", tooltipKey: "tooltip_company_dashboard", icon: LayoutDashboard },
  {
    href: "/tracker/company/services/register/",
    label: "Serviços prestados",
    tooltipKey: "tooltip_company_services",
    icon: BriefcaseBusiness,
    children: [
      { href: "/tracker/company/services/register/", label: "Registar", icon: PlusCircle },
      { href: "/tracker/company/services/invoices/", label: "Faturar", icon: FileText },
      { href: "/tracker/company/services/", label: "Análise", icon: ChartNoAxesCombined },
    ],
  },
  {
    href: "/tracker/company/records/add/?flow=expense&record_type=expense",
    label: "Movimentos",
    labelKey: "company_tabs_records",
    tooltipKey: "tooltip_company_add_record",
    icon: CircleDollarSign,
    children: [
      { href: "/tracker/company/records/add/?flow=expense&record_type=expense", label: "Despesa", icon: ReceiptText },
      { href: "/tracker/company/records/add/?flow=income&record_type=income", label: "Recebimento", icon: PlusCircle },
      { href: "/tracker/company/records/", label: "Análise", icon: ListChecks },
    ],
  },
  {
    href: "/tracker/company/documents/",
    label: "Documentos",
    labelKey: "company_documents",
    tooltipKey: "tooltip_company_add_document",
    icon: FileText,
    children: [
      { href: "/tracker/company/documents/add/", label: "Registar documentos", icon: FilePlus2 },
      { href: "/tracker/company/records/scan/", label: "Registar faturas", icon: QrCode },
    ],
  },
  { href: "/tracker/company/bank-reconciliation/", label: "Reconcile", labelKey: "company_reconciliation", tooltipKey: "tooltip_company_reconcile", icon: Scale },
  { href: "/tracker/company/scheduled/", label: "Scheduled", labelKey: "company_scheduled", tooltipKey: "tooltip_company_scheduled", icon: Bell },
  { href: "/tracker/company/timesheets/", label: "Timesheets", labelKey: "company_timesheets", tooltipKey: "tooltip_company_timesheets", icon: Clock3 },
  { href: "/tracker/company/calculators/mileage/", label: "Mileage", labelKey: "company_mileage_title", tooltipKey: "tooltip_company_mileage", icon: Calculator },
  { href: "/tracker/company/projects/", label: "Projects", labelKey: "company_projects", tooltipKey: "tooltip_company_projects", icon: FolderKanban },
];

export const companyStructureNavItems: AppNavItem[] = [
  { href: "/tracker/company/employees/", label: "Employees", labelKey: "company_employees", tooltipKey: "tooltip_company_employees", icon: Users },
  { href: "/tracker/company/vehicles/", label: "Vehicles", labelKey: "company_vehicles", tooltipKey: "tooltip_company_vehicles", icon: Car },
  { href: "/tracker/company/infrastructures/", label: "Infrastructure", labelKey: "company_infrastructures", tooltipKey: "tooltip_company_infrastructures", icon: Wrench },
  { href: "/tracker/company/bank-accounts/", label: "Bank accounts", labelKey: "company_bank_accounts_title", tooltipKey: "tooltip_company_bank_accounts", icon: Landmark },
  { href: "/tracker/company/counterparties/", label: "Entities", labelKey: "company_counterparties_title", tooltipKey: "tooltip_company_counterparties", icon: Building2 },
  { href: "/tracker/company/expense-rules/", label: "Rules", labelKey: "company_expense_rules_title", tooltipKey: "tooltip_company_expense_rules", icon: Settings },
  { href: "/tracker/company/setup/", label: "Structure", labelKey: "company_structure_setup", tooltipKey: "tooltip_company_structure_setup", icon: Building2 },
];

export const companyInsightNavItems: AppNavItem[] = [
  { href: "/tracker/company/reports/expenses/", label: "Reports", labelKey: "company_reports", tooltipKey: "tooltip_company_reports", icon: ChartNoAxesCombined },
  { href: "/tracker/company/calculators/fiscal/", label: "Taxes", labelKey: "company_fiscal_calculator", tooltipKey: "tooltip_company_fiscal_calculator", icon: Landmark },
  { href: "/tracker/company/payroll/", label: "Salary payments", labelKey: "company_salary_payment_title", tooltipKey: "tooltip_company_payroll", icon: PlusCircle },
];

export const companySettingsNavItems: AppNavItem[] = [
  { href: "/tracker/company/settings/taxes/", label: "Settings", labelKey: "company_settings", tooltipKey: "tooltip_company_taxes", icon: Settings },
  { href: "/tracker/company/switch-personal/", label: "Switch workspace", labelKey: "company_switch_to_personal_short", tooltipKey: "tooltip_company_switch_to_personal", icon: ArrowLeftRight },
];

export const companyNavGroups: AppNavGroup[] = [
  {
    id: "company-main",
    label: "Operate",
    labelKey: "company_nav_group_operate",
    defaultOpen: true,
    items: companyPrimaryNavItems,
  },
  {
    id: "company-structure",
    label: "Structure",
    labelKey: "company_nav_group_structure",
    items: companyStructureNavItems,
  },
  {
    id: "company-insights",
    label: "Insights",
    labelKey: "company_nav_group_insights",
    items: companyInsightNavItems,
  },
  {
    id: "company-settings",
    label: "Settings",
    labelKey: "company_nav_group_settings",
    items: companySettingsNavItems,
  },
];

export const companyNavItems: AppNavItem[] = companyNavGroups.flatMap((group) =>
  group.items.flatMap((item) => [item, ...(item.children || [])]),
);

export const accountNavItems: AppNavItem[] = [
  { href: "/help/", label: "Help", labelKey: "help", tooltipKey: "help_description", icon: CircleHelp },
  { href: "/edit-profile/", label: "Profile", labelKey: "my_profile", tooltipKey: "tooltip_account_profile", icon: Settings },
  { href: "/change-password/", label: "Password", labelKey: "change_password", tooltipKey: "tooltip_account_password", icon: Settings },
];
