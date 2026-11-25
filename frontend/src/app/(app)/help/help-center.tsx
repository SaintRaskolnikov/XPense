"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { ArrowRight, BookOpen, Search, ShieldCheck } from "lucide-react";
import { translate, type TranslationMap } from "@/lib/i18n";

type HelpArticle = {
  id: string;
  titleKey: string;
  titleFallback: string;
  summaryKey: string;
  summaryFallback: string;
  stepsKey: string;
  stepsFallback: string;
  href?: string;
};

type HelpSection = {
  id: string;
  titleKey: string;
  titleFallback: string;
  defaultOpen?: boolean;
  articles: HelpArticle[];
};

type HelpCenterProps = {
  translations: TranslationMap;
};

const sections: HelpSection[] = [
  {
    id: "start",
    titleKey: "help_section_start",
    titleFallback: "Start here",
    defaultOpen: true,
    articles: [
      {
        id: "workspace",
        titleKey: "help_article_workspace_title",
        titleFallback: "Understand your workspaces",
        summaryKey: "help_article_workspace_summary",
        summaryFallback: "Personal and company finances are separate areas with separate permissions.",
        stepsKey: "help_article_workspace_steps",
        stepsFallback: "Use Personal for your own finances.\nSwitch to Company when working with company records.\nCheck the workspace name before creating or paying anything.\nCompany actions are authorised by Django and are never based only on the interface.",
        href: "/tracker/dashboard/",
      },
      {
        id: "navigation",
        titleKey: "help_article_navigation_title",
        titleFallback: "Find a function quickly",
        summaryKey: "help_article_navigation_summary",
        summaryFallback: "Use the search box in the top bar to find pages and actions.",
        stepsKey: "help_article_navigation_steps",
        stepsFallback: "Click the search box in the top bar.\nType a function such as salary, mileage, QR, projects, or reconciliation.\nSelect a result to open the relevant page.\nUse the sidebar groups when you want to browse the complete workspace.",
      },
      {
        id: "security",
        titleKey: "help_article_security_title",
        titleFallback: "Use XPense safely",
        summaryKey: "help_article_security_summary",
        summaryFallback: "Keep financial data, sessions, documents, and permissions protected.",
        stepsKey: "help_article_security_steps",
        stepsFallback: "Use a unique password and update it from your profile.\nNever share your session, password, or CSRF information.\nGive company members only the permissions they need.\nReview payments and tax movements before executing them.",
        href: "/change-password/",
      },
    ],
  },
  {
    id: "personal",
    titleKey: "help_section_personal",
    titleFallback: "Personal finances",
    articles: [
      {
        id: "personal-movements",
        titleKey: "help_article_personal_movements_title",
        titleFallback: "Create and manage a personal movement",
        summaryKey: "help_article_personal_movements_summary",
        summaryFallback: "Register income, expenses, transfers, and shared movements.",
        stepsKey: "help_article_personal_movements_steps",
        stepsFallback: "Open Add movement.\nChoose the movement type and enter the description, category, date, and amount.\nReview VAT, withholding, payment status, and account when shown.\nSave, then open the movement from the dashboard or movements list to edit, repeat, or delete it.",
        href: "/tracker/add-transaction/",
      },
      {
        id: "personal-qr",
        titleKey: "help_article_personal_qr_title",
        titleFallback: "Add a movement with a QR code",
        summaryKey: "help_article_personal_qr_summary",
        summaryFallback: "Read a Portuguese fiscal QR code and use it to prefill a personal expense.",
        stepsKey: "help_article_personal_qr_steps",
        stepsFallback: "Open Add movement and choose the QR option.\nAllow camera access or paste the QR payload manually.\nConfirm the merchant, date, and amount that were read.\nComplete the remaining fields and save the movement.",
        href: "/tracker/add-transaction/",
      },
      {
        id: "subscriptions",
        titleKey: "help_article_subscriptions_title",
        titleFallback: "Manage subscriptions and renewals",
        summaryKey: "help_article_subscriptions_summary",
        summaryFallback: "Keep recurring personal expenses in one place and accept each renewal deliberately.",
        stepsKey: "help_article_subscriptions_steps",
        stepsFallback: "Open Subscriptions and create the recurring item with amount, period, category, and start date.\nKeep it active while the charge is expected.\nWhen renewal is due, open it from the dashboard or subscriptions page.\nAccept the expense to create this month's movement, or cancel the subscription when it should stop.",
        href: "/tracker/subscriptions/",
      },
      {
        id: "goals",
        titleKey: "help_article_goals_title",
        titleFallback: "Plan and track a goal",
        summaryKey: "help_article_goals_summary",
        summaryFallback: "Set a target amount and follow contributions over time.",
        stepsKey: "help_article_goals_steps",
        stepsFallback: "Open Goals.\nCreate a goal with a name, target amount, and optional date.\nAdd or link contributions as money is set aside.\nUse progress and remaining values to decide the next contribution.",
        href: "/tracker/goals-progress/",
      },
      {
        id: "investments",
        titleKey: "help_article_investments_title",
        titleFallback: "Track savings and investments",
        summaryKey: "help_article_investments_summary",
        summaryFallback: "Record each plan separately and monitor its current value, return assumptions, and indicative projection.",
        stepsKey: "help_article_investments_steps",
        stepsFallback: "Open Investments and choose Add investment.\nEnter the provider, product type, initial capital, current value, and dates.\nSet the annual rate, fees, estimated tax, and whether interest capitalises.\nFor variable or step rates, add a dated rate change for each change in conditions.\nReview the gross interest, fees, tax, and projected value as an estimate, then update the current value whenever the provider statement changes.",
        href: "/tracker/investments/",
      },
      {
        id: "teams",
        titleKey: "help_article_teams_title",
        titleFallback: "Share expenses with a team",
        summaryKey: "help_article_teams_summary",
        summaryFallback: "Record shared expenses and settle balances without exposing unrelated data.",
        stepsKey: "help_article_teams_steps",
        stepsFallback: "Open Teams and create or join the correct team.\nAdd the shared movement and select the people involved.\nReview the split before saving.\nConfirm settlements when a member pays, and keep personal exclusions separate from the team record.",
        href: "/team/list/",
      },
      {
        id: "personal-projects",
        titleKey: "help_article_personal_projects_title",
        titleFallback: "Track a personal project",
        summaryKey: "help_article_personal_projects_summary",
        summaryFallback: "Keep the budget, expenses, taxes, and documents for a project together.",
        stepsKey: "help_article_personal_projects_steps",
        stepsFallback: "Open Projects and create a project with a budget and source account.\nChoose whether its movements also appear in the main movements list.\nAdd expenses or income inside the project.\nRegister project taxes and mark them paid when the outgoing movement is made.\nAttach documents to the project movement they support.",
        href: "/tracker/projects/",
      },
      {
        id: "personal-position",
        titleKey: "help_article_personal_position_title",
        titleFallback: "Read your integrated position",
        summaryKey: "help_article_personal_position_summary",
        summaryFallback: "See the combined personal result by period and category.",
        stepsKey: "help_article_personal_position_steps",
        stepsFallback: "Open Position.\nChoose the period or year to analyse.\nCompare income, expenses, balances, and category totals.\nOpen the related movement when a value needs correction.",
        href: "/tracker/integrated-position/",
      },
    ],
  },
  {
    id: "company",
    titleKey: "help_section_company",
    titleFallback: "Company operations",
    articles: [
      {
        id: "company-dashboard",
        titleKey: "help_article_company_dashboard_title",
        titleFallback: "Read the company dashboard",
        summaryKey: "help_article_company_dashboard_summary",
        summaryFallback: "Use the dashboard to see cash, income, expenses, tax values, documents, and pending actions.",
        stepsKey: "help_article_company_dashboard_steps",
        stepsFallback: "Open your user profile and choose Create company to add a separate company to your account. Then switch to Company and open the dashboard.\nUse the company selector and Open company to switch between your companies and companies you can access. The active company appears above each company page. The selection is shared by tabs in the same session; refresh other tabs after switching and check the active company before making changes.\nSelect the month when a period filter is available.\nReview bank balance, receivables, payables, result, documents, reconciliation, and due activities.\nOpen the relevant action directly from the dashboard instead of searching through the records list.",
        href: "/tracker/company/",
      },
      {
        id: "company-records",
        titleKey: "help_article_company_records_title",
        titleFallback: "Create a company record",
        summaryKey: "help_article_company_records_summary",
        summaryFallback: "Record a company income, expense, payroll, tax, or transfer with the appropriate fields.",
        stepsKey: "help_article_company_records_steps",
        stepsFallback: "Open Records and choose New record.\nChoose the record type and complete the essential fields; open the other sections when needed.\nFor an expense, choose the company account or employee who paid. A new paid expense reduces the selected company account balance automatically; do not deduct it again manually.\nHistorical records created before this feature do not automatically change account balances, even when edited. Check their balances manually.\nAttach the supporting document when available.",
        href: "/tracker/company/records/",
      },
      {
        id: "company-services",
        titleKey: "help_article_company_services_title",
        titleFallback: "Track services and receipts",
        summaryKey: "help_article_company_services_summary",
        summaryFallback: "Record procedures with optional amounts and reconcile partial or total receipts.",
        stepsKey: "help_article_company_services_steps",
        stepsFallback: "Open Services provided in the company dashboard. Add the entity, date and procedures; search the surgical catalogue or enter your own name. Leave unknown amounts blank and update them later.\nRecord a receipt by entering its total or procedure amounts. Creating a movement increases the selected account balance; check its fiscal details separately.\nAlternatively, associate a paid income movement. Its available amount can be shared across notes without creating a second movement or changing the balance.\nFilter the chart by one or more procedures, clients and payment dates. Values include only receipts allocated to procedures; totals without allocations and receipts without a payment date are shown separately.\nEdit allocations later, remove a receipt to correct it, or reopen a settled note. Before removing a procedure, remove its receipt allocations.\nConfirm before deleting a note. Unshared movements created for the note are removed, their account balances reversed and matched bank lines released. Existing or shared movements are retained. These actions do not transfer money.",
        href: "/tracker/company/services/",
      },
      {
        id: "company-reimbursements",
        titleKey: "help_article_company_reimbursements_title",
        titleFallback: "Track employee-paid expenses",
        summaryKey: "help_article_company_reimbursements_summary",
        summaryFallback: "Record who paid personally and reimburse them in full or in instalments.",
        stepsKey: "help_article_company_reimbursements_steps",
        stepsFallback: "Create an expense or scan its invoice and select the employee who paid personally. Leave the company account empty and mark the supplier payment paid.\nOpen Owed to employees on the company dashboard and choose the expense.\nAfter paying the employee, record the amount, date, company account and optional reference. Each payment reduces that account's balance; do not deduct it again manually. It does not create a second expense.\nUse Correct a mistaken entry only to undo an incorrect record; this restores the account balance and amount owed, but does not transfer money.\nRecord history starts when this feature is installed; older changes cannot be reconstructed. It tracks financial-record changes, not all company actions.",
        href: "/tracker/company/",
      },
      {
        id: "company-qr",
        titleKey: "help_article_company_qr_title",
        titleFallback: "Read an invoice QR code",
        summaryKey: "help_article_company_qr_summary",
        summaryFallback: "Create a paid company expense and its document from a Portuguese invoice QR code.",
        stepsKey: "help_article_company_qr_steps",
        stepsFallback: "Open Scan invoice.\nScan the QR code or paste its fiscal payload.\nAttach a photo of the receipt or invoice.\nChoose the project when the document belongs to one.\nConfirm the extracted data and submit. The record and document are linked automatically.\nWhen the QR includes withholding, the supplier movement records the net payment and a separate scheduled tax movement records the amount payable to the tax authority. Review the suggested deadline and execute the tax payment from Scheduled movements.",
        href: "/tracker/company/records/scan/",
      },
      {
        id: "company-documents",
        titleKey: "help_article_company_documents_title",
        titleFallback: "Manage documents and missing-document alerts",
        summaryKey: "help_article_company_documents_summary",
        summaryFallback: "Keep invoices and receipts attached to the exact movements they support.",
        stepsKey: "help_article_company_documents_steps",
        stepsFallback: "Open Documents when the dashboard reports missing documents.\nOnly movements that require a document are listed individually.\nSelect the movement before uploading or linking its file.\nKilometre records do not require a document.\nReview the movement after linking to confirm the attachment.",
        href: "/tracker/company/documents/",
      },
      {
        id: "company-scheduled",
        titleKey: "help_article_company_scheduled_title",
        titleFallback: "Execute scheduled payments",
        summaryKey: "help_article_company_scheduled_summary",
        summaryFallback: "Turn pending scheduled records into paid outgoing movements.",
        stepsKey: "help_article_company_scheduled_steps",
        stepsFallback: "Open Scheduled.\nSelect one or more records using the checkboxes.\nChoose a fallback bank account, or keep each record's account.\nClick Execute selected.\nConfirm the movements in Records and reconcile them with the bank statement later.",
        href: "/tracker/company/scheduled/",
      },
      {
        id: "company-reconcile",
        titleKey: "help_article_company_reconcile_title",
        titleFallback: "Reconcile a bank account",
        summaryKey: "help_article_company_reconcile_summary",
        summaryFallback: "Compare imported bank movements with XPense records and mark matches safely.",
        stepsKey: "help_article_company_reconcile_steps",
        stepsFallback: "Open Reconciliation and choose the bank account.\nImport the bank CSV with date, label, amount, and optional reference columns.\nReview the suggested records and compare amounts.\nMatch the correct record, or ignore a line that does not belong to XPense.\nUndo a match if it was linked incorrectly.",
        href: "/tracker/company/bank-reconciliation/",
      },
      {
        id: "company-structure",
        titleKey: "help_article_company_structure_title",
        titleFallback: "Maintain company structure",
        summaryKey: "help_article_company_structure_summary",
        summaryFallback: "Manage employees, vehicles, infrastructure, accounts, entities, and expense rules.",
        stepsKey: "help_article_company_structure_steps",
        stepsFallback: "Open Structure in the company sidebar.\nCreate or edit employees, vehicles, infrastructure, bank accounts, entities, and rules.\nUse active status to control which resources appear in forms.\nSet defaults such as salary, monthly hours, vehicle kilometre rate, and bank account.\nReview permissions before giving another member access.",
        href: "/tracker/company/setup/",
      },
      {
        id: "company-members",
        titleKey: "help_article_company_members_title",
        titleFallback: "Invite company members safely",
        summaryKey: "help_article_company_members_summary",
        summaryFallback: "Invite a known username or email without exposing a list of all users.",
        stepsKey: "help_article_company_members_steps",
        stepsFallback: "Open the company member management area.\nEnter the exact username or email of the person.\nChoose the role and minimum permissions required.\nSend the request.\nThe person must accept or deny it from their own notifications before access is active.",
        href: "/tracker/company/setup/",
      },
      {
        id: "company-projects",
        titleKey: "help_article_company_projects_title",
        titleFallback: "Track a company project",
        summaryKey: "help_article_company_projects_summary",
        summaryFallback: "Separate project budgets, movements, taxes, members, and documents from the main company view.",
        stepsKey: "help_article_company_projects_steps",
        stepsFallback: "Open Company → Projects and create the project.\nSet the budget and source bank account.\nChoose whether project movements appear in the main company records list.\nSelect only the company members who should access the project.\nAdd movements, taxes, and documents inside the project.",
        href: "/tracker/company/projects/",
      },
    ],
  },
  {
    id: "people",
    titleKey: "help_section_people",
    titleFallback: "People, time, and remuneration",
    articles: [
      {
        id: "employees",
        titleKey: "help_article_employees_title",
        titleFallback: "Configure an employee",
        summaryKey: "help_article_employees_summary",
        summaryFallback: "The employee record supplies the salary, hourly rate, overtime, and mileage calculations.",
        stepsKey: "help_article_employees_steps",
        stepsFallback: "Open Company → Structure → Employees.\nEnter the employee's salary basis, gross salary, contractual monthly hours, and role.\nUse a manual hourly rate only when it should override the calculated value.\nSave the employee as active when they should appear in payroll and timesheets.\nUpdate the record when the contract or rates change.",
        href: "/tracker/company/employees/",
      },
      {
        id: "timesheets",
        titleKey: "help_article_timesheets_title",
        titleFallback: "Record work intervals",
        summaryKey: "help_article_timesheets_summary",
        summaryFallback: "Register full or half-hour intervals, including multiple entities on the same day.",
        stepsKey: "help_article_timesheets_steps",
        stepsFallback: "Open Timesheets and choose the month.\nSelect the employee.\nEnter the start and end date and time in 30-minute increments.\nEnter the client, company, or project for that interval.\nApprove the interval so overtime can be calculated.\nEdit or delete unpaid entries when necessary; paid entries keep their settlement history.",
        href: "/tracker/company/timesheets/",
      },
      {
        id: "salary",
        titleKey: "help_article_salary_title",
        titleFallback: "Pay a monthly salary",
        summaryKey: "help_article_salary_summary",
        summaryFallback: "Create the net salary movement and the separate IRS and Social Security movements.",
        stepsKey: "help_article_salary_steps",
        stepsFallback: "Configure the employee, default bank account, and fiscal rates first.\nOpen Salary payments and select the employee.\nChoose Base only, All overtime, or Overtime up to limit.\nEnter a half-hour limit when using the capped option.\nClick Record salary payment.\nThe net salary is paid immediately; tax movements remain scheduled until you execute them from Scheduled.\nPreviously unpaid overtime remains available and paid intervals are not charged again.",
        href: "/tracker/company/payroll/",
      },
      {
        id: "mileage",
        titleKey: "help_article_mileage_title",
        titleFallback: "Pay kilometres",
        summaryKey: "help_article_mileage_summary",
        summaryFallback: "Calculate a business trip reimbursement from kilometres and the applicable rate.",
        stepsKey: "help_article_mileage_steps",
        stepsFallback: "Configure an active employee and vehicle.\nOpen Price per kilometre.\nSelect the employee, vehicle, date, account, origin, destination, and business purpose.\nConfirm or change the rate per kilometre.\nReview kilometres × rate.\nClick Calculate and register. The paid expense movement is created and no document is required for a kilometre record.",
        href: "/tracker/company/calculators/mileage/",
      },
    ],
  },
  {
    id: "fiscal",
    titleKey: "help_section_fiscal",
    titleFallback: "Taxes and reports",
    articles: [
      {
        id: "tax-settings",
        titleKey: "help_article_tax_settings_title",
        titleFallback: "Maintain fiscal assumptions",
        summaryKey: "help_article_tax_settings_summary",
        summaryFallback: "Keep editable rates and deadlines aligned with the company's current advice.",
        stepsKey: "help_article_tax_settings_steps",
        stepsFallback: "Open Company → Settings → Tax settings.\nReview the year, VAT options, withholding options, Social Security rates, IRS default, IRC rates, and kilometre rates.\nReview payment entities, responsible parties, and deadline rules.\nUpdate assumptions when legislation or professional advice changes.\nUse the legal reference and notes fields to record why a value was changed.",
        href: "/tracker/company/settings/taxes/",
      },
      {
        id: "tax-calculators",
        titleKey: "help_article_tax_calculators_title",
        titleFallback: "Use the tax calculators",
        summaryKey: "help_article_tax_calculators_summary",
        summaryFallback: "Preview transaction taxes, payroll amounts, IRC, and autonomous taxation.",
        stepsKey: "help_article_tax_calculators_steps",
        stepsFallback: "Open Taxes.\nChoose Transaction, Payroll, IRC, or Autonomous taxation.\nEnter the taxable base and choose the applicable rates and treatment.\nClick Calculate and review each entity, responsible party, and amount.\nGenerate period obligations only after checking the assumptions.\nUse the resulting obligations or records to make the actual payment.",
        href: "/tracker/company/calculators/fiscal/",
      },
      {
        id: "dividends",
        titleKey: "help_article_dividends_title",
        titleFallback: "Understand dividend distributions",
        summaryKey: "help_article_dividends_summary",
        summaryFallback: "The calculator can preview dividend withholding, but the complete payout workflow is not yet available.",
        stepsKey: "help_article_dividends_steps",
        stepsFallback: "Open Taxes and choose Transaction.\nChoose Expense / payment, VAT 0%, Not subject to VAT, and Dividend distribution.\nEnter the gross distribution and the applicable withholding rate.\nClick Calculate to preview gross, withholding, and net cash.\nDo not treat this preview as a completed dividend payment. A dedicated workflow still needs to create the shareholder payment, withholding obligation, and supporting distribution record.",
        href: "/tracker/company/calculators/fiscal/",
      },
      {
        id: "reports",
        titleKey: "help_article_reports_title",
        titleFallback: "Analyse company movements",
        summaryKey: "help_article_reports_summary",
        summaryFallback: "Filter, compare, and export company financial activity.",
        stepsKey: "help_article_reports_steps",
        stepsFallback: "Open Reports.\nChoose the period, movement type, category, entity, project, payment, or accounting filters.\nReview income, expenses, taxes, and outstanding values.\nSave a view when the same analysis will be reused.\nExport only after checking that the filters and period are correct.",
        href: "/tracker/company/reports/expenses/",
      },
    ],
  },
  {
    id: "account",
    titleKey: "help_section_account",
    titleFallback: "Account and requests",
    articles: [
      {
        id: "profile",
        titleKey: "help_article_profile_title",
        titleFallback: "Manage your profile and language",
        summaryKey: "help_article_profile_summary",
        summaryFallback: "Update identity, profile picture, language, and account preferences.",
        stepsKey: "help_article_profile_steps",
        stepsFallback: "Open Profile from the account section.\nUpdate your details and preferred language.\nSave and reload the page if a label does not change immediately.\nUse Change password for credentials and Delete profile only when you intend to permanently remove the account.",
        href: "/edit-profile/",
      },
      {
        id: "notifications",
        titleKey: "help_article_notifications_title",
        titleFallback: "Handle notifications and requests",
        summaryKey: "help_article_notifications_summary",
        summaryFallback: "Review company invitations, expense alerts, settlements, and requests.",
        stepsKey: "help_article_notifications_steps",
        stepsFallback: "Open Notifications when the bell shows a pending item.\nUse the filters to find invitations, expenses, settlements, or unread items.\nOpen the related page before accepting a financial action.\nAccept or deny company access from your own profile; an administrator never sees a global user list.",
        href: "/tracker/notifications/",
      },
    ],
  },
];

export function HelpCenter({ translations }: HelpCenterProps) {
  const [query, setQuery] = useState("");
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const visibleSections = useMemo(() => sections.map((section) => ({
    ...section,
    articles: section.articles.filter((article) => {
      if (!normalizedQuery) {
        return true;
      }
      const text = [
        translate(translations, article.titleKey, article.titleFallback),
        translate(translations, article.summaryKey, article.summaryFallback),
        translate(translations, article.stepsKey, article.stepsFallback),
      ].join(" ").toLocaleLowerCase();
      return text.includes(normalizedQuery);
    }),
  })).filter((section) => section.articles.length), [normalizedQuery, translations]);

  return (
    <div className="min-w-0 space-y-8">
      <header className="max-w-3xl">
        <div className="flex items-center gap-3 text-emerald-700">
          <BookOpen className="h-5 w-5" aria-hidden="true" />
          <p className="text-sm font-semibold uppercase tracking-wide">{t("help", "Help")}</p>
        </div>
        <h1 className="mt-2 text-3xl font-semibold tracking-normal text-slate-950 sm:text-4xl">
          {t("help_title", "XPense help center")}
        </h1>
        <p className="mt-3 text-base leading-relaxed text-slate-600">
          {t("help_description", "Follow clear step-by-step guides for the main personal and company functions.")}
        </p>
      </header>

      <div className="relative max-w-2xl">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" aria-hidden="true" />
        <label htmlFor="help-search" className="sr-only">{t("help_search_label", "Search help")}</label>
        <input
          id="help-search"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={t("help_search_placeholder", "Search a function or task...")}
          className="h-12 w-full rounded-md border border-slate-200 bg-white pl-10 pr-4 text-sm text-slate-950 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100"
        />
      </div>

      <div className="flex items-start gap-3 border-l-4 border-emerald-500 bg-emerald-50 px-4 py-3 text-sm text-emerald-950">
        <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" aria-hidden="true" />
        <p>
          <strong className="font-semibold">{t("help_safety_title", "Important")}: </strong>
          {t("help_safety_text", "Check the workspace, period, bank account, and calculated values before saving or executing a payment. Tax settings are editable assumptions and should be confirmed with your accountant.")}
        </p>
      </div>

      <div className="space-y-1">
        {visibleSections.map((section) => (
          <details key={section.id} open={Boolean(normalizedQuery) || section.defaultOpen} className="border-b border-slate-200 py-5">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-xl font-semibold text-slate-950 marker:hidden">
              <span>{t(section.titleKey, section.titleFallback)}</span>
              <span className="text-sm font-normal text-slate-500">{section.articles.length}</span>
            </summary>
            <div className="mt-4 grid min-w-0 gap-4 lg:grid-cols-2">
              {section.articles.map((article) => {
                const steps = t(article.stepsKey, article.stepsFallback).split("\n").filter(Boolean);
                return (
                  <article key={article.id} className="min-w-0 rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                    <h2 className="text-lg font-semibold text-slate-950">{t(article.titleKey, article.titleFallback)}</h2>
                    <p className="mt-1 text-sm leading-relaxed text-slate-600">{t(article.summaryKey, article.summaryFallback)}</p>
                    <p className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate-500">{t("help_steps_label", "Steps")}</p>
                    <ol className="mt-2 list-decimal space-y-2 pl-5 text-sm leading-relaxed text-slate-700">
                      {steps.map((step, index) => <li key={`${article.id}-${index}`}>{step}</li>)}
                    </ol>
                    {article.href ? (
                      <Link href={article.href} className="mt-5 inline-flex items-center gap-2 text-sm font-semibold text-emerald-700 hover:text-emerald-800">
                        {t("help_open_function", "Open function")}
                        <ArrowRight className="h-4 w-4" aria-hidden="true" />
                      </Link>
                    ) : null}
                  </article>
                );
              })}
            </div>
          </details>
        ))}
      </div>

      {!visibleSections.length ? (
        <p className="rounded-lg border border-slate-200 bg-white px-4 py-8 text-center text-sm text-slate-600">
          {t("help_search_no_results", "No help topics match your search.")}
        </p>
      ) : null}
    </div>
  );
}
