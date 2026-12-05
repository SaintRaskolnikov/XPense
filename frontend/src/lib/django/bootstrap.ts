import "server-only";

import { djangoFetch } from "@/lib/django/client";
import type {
  BalanceDataRow,
  BootstrapPayload,
  CategoryReportRow,
  CompanyActivitiesPayload,
  CompanyBankReconciliationPayload,
  CompanyExpenseAnalysisPayload,
  CompanyFiscalCalculatorPayload,
  CompanyFormPayload,
  CompanyMileageCalculatorPayload,
  CompanyOverviewPayload,
  CompanyPayrollCalculatorPayload,
  CompanySalaryPaymentPayload,
  CompanyTimesheetPayload,
  CompanyResourceDetailPayload,
  CompanyResourceListPayload,
  CompanyQrPayerOptions,
  CompanyScheduledPayload,
  ContributionDetailPayload,
  GoalDetailPayload,
  GoalsPayload,
  IntegratedPositionPayload,
  InvestmentDetailPayload,
  InvestmentsPayload,
  MonthlyReportRow,
  NotificationsPayload,
  PersonalDashboardPayload,
  PersonalBankStatementPayload,
  ProjectDetailPayload,
  ProjectsPayload,
  ProfilePayload,
  SplitContextPayload,
  SubscriptionDetailPayload,
  SubscriptionsPayload,
  TeamDetailsPayload,
  TeamEditPayload,
  TeamsPayload,
  TransactionDetailPayload,
  TransactionOptionsPayload,
} from "@/types/xpense";

export async function getBootstrap() {
  return djangoFetch<BootstrapPayload | null>("/api/v1/bootstrap/", {}, { authenticated: true });
}

export async function getCompanyQrPayerOptions() {
  return djangoFetch<CompanyQrPayerOptions>("/api/v1/company/records/scan/", {}, { authenticated: false });
}

export async function getCompanyRecordHistory(page: string) {
  const query = new URLSearchParams({ page });
  return djangoFetch<{
    events: Array<{ id: number; recordId: number; action: string; at: string; actor: string; snapshot: Record<string, unknown> }>;
    page: number;
    pages: number;
  } | null>(`/api/v1/company/records/history/?${query}`, {}, { authenticated: true });
}

export async function getPersonalDashboard(params: { start?: string; end?: string; page?: string; pageSize?: string } = {}) {
  const query = new URLSearchParams();
  if (params.start) {
    query.set("start", params.start);
  }

  if (params.end) {
    query.set("end", params.end);
  }
  if (params.page) query.set("page", params.page);
  if (params.pageSize) query.set("page_size", params.pageSize);

  return djangoFetch<PersonalDashboardPayload | null>(
    `/api/v1/personal/dashboard/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getPersonalBankStatement() {
  return djangoFetch<PersonalBankStatementPayload>(
    "/api/v1/personal/bank-statement/",
    {},
    { authenticated: true },
  );
}

export async function getPersonalProjects() {
  return djangoFetch<ProjectsPayload | null>("/api/v1/projects/", {}, { authenticated: true });
}

export async function getPersonalProject(projectId: string | number) {
  return djangoFetch<ProjectDetailPayload | null>(`/api/v1/projects/${projectId}/`, {}, { authenticated: true });
}

export async function getSubscriptions() {
  return djangoFetch<SubscriptionsPayload | null>(
    "/api/v1/subscriptions/",
    {},
    { authenticated: true },
  );
}

export async function getSubscription(subscriptionId: string | number) {
  return djangoFetch<SubscriptionDetailPayload | null>(
    `/api/v1/subscriptions/${subscriptionId}/`,
    {},
    { authenticated: true },
  );
}

export async function getGoals() {
  return djangoFetch<GoalsPayload | null>("/api/v1/goals/", {}, { authenticated: true });
}

export async function getGoal(goalId: string | number) {
  return djangoFetch<GoalDetailPayload | null>(
    `/api/v1/goals/${goalId}/`,
    {},
    { authenticated: true },
  );
}

export async function getInvestments(params: { page?: string; pageSize?: string } = {}) {
  const query = new URLSearchParams();
  if (params.page) query.set("page", params.page);
  if (params.pageSize) query.set("page_size", params.pageSize);
  return djangoFetch<InvestmentsPayload | null>(`/api/v1/investments/${query.size ? `?${query.toString()}` : ""}`, {}, { authenticated: true });
}

export async function getInvestment(investmentId: string | number) {
  return djangoFetch<InvestmentDetailPayload | null>(
    `/api/v1/investments/${investmentId}/`,
    {},
    { authenticated: true },
  );
}

export async function getTransactionOptions() {
  return djangoFetch<TransactionOptionsPayload | null>(
    "/api/v1/transactions/options/",
    {},
    { authenticated: true },
  );
}

export async function getTransaction(transactionHash: string) {
  return djangoFetch<TransactionDetailPayload | null>(
    `/api/v1/transactions/${transactionHash}/`,
    {},
    { authenticated: true },
  );
}

export async function getSplitContext(transactionHash: string) {
  return djangoFetch<SplitContextPayload | null>(
    `/api/v1/transactions/${transactionHash}/contributions/`,
    {},
    { authenticated: true },
  );
}

export async function getContribution(contributionId: string | number) {
  return djangoFetch<ContributionDetailPayload | null>(
    `/api/v1/contributions/${contributionId}/exclude/`,
    {},
    { authenticated: true },
  );
}

export async function getTeams() {
  return djangoFetch<TeamsPayload | null>("/api/v1/teams/", {}, { authenticated: true });
}

export async function getTeam(teamCode: string) {
  return djangoFetch<TeamEditPayload | null>(
    `/api/v1/teams/${teamCode}/`,
    {},
    { authenticated: true },
  );
}

export async function getTeamDetails(teamCode: string, focus?: string) {
  const query = new URLSearchParams();
  if (focus) {
    query.set("focus", focus);
  }
  return djangoFetch<TeamDetailsPayload | null>(
    `/api/v1/teams/${teamCode}/details/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getNotifications(filter?: string, page?: string) {
  const query = new URLSearchParams();
  if (filter) {
    query.set("filter", filter);
  }
  if (page) {
    query.set("page", page);
  }
  return djangoFetch<NotificationsPayload | null>(
    `/api/v1/notifications/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getProfile() {
  return djangoFetch<ProfilePayload | null>("/api/v1/auth/profile/", {}, { authenticated: true });
}

export async function getIntegratedPosition() {
  return djangoFetch<IntegratedPositionPayload | null>(
    "/api/v1/reports/integrated-position/",
    {},
    { authenticated: true },
  );
}

export async function getBalanceData() {
  return djangoFetch<BalanceDataRow[] | null>("/api/v1/reports/balance-data/", {}, { authenticated: true });
}

export async function getMonthlyReport() {
  return djangoFetch<MonthlyReportRow[] | null>("/api/v1/reports/monthly/", {}, { authenticated: true });
}

export async function getCategoryReport() {
  return djangoFetch<CategoryReportRow[] | null>("/api/v1/reports/category/", {}, { authenticated: true });
}

export async function getCompanyOverview(params: { year?: string; month?: string; summary?: boolean; recent_page?: string; page_size?: string } = {}) {
  const query = new URLSearchParams();
  if (params.year) {
    query.set("year", params.year);
  }
  if (params.month) {
    query.set("month", params.month);
  }
  if (params.summary) query.set("summary", "1");
  if (params.recent_page) query.set("recent_page", params.recent_page);
  if (params.page_size) query.set("page_size", params.page_size);
  return djangoFetch<CompanyOverviewPayload | null>(
    `/api/v1/company/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyProjects() {
  return djangoFetch<ProjectsPayload | null>("/api/v1/company/projects/", {}, { authenticated: true });
}

export async function getCompanyProject(projectId: string | number) {
  return djangoFetch<ProjectDetailPayload | null>(`/api/v1/company/projects/${projectId}/`, {}, { authenticated: true });
}

export async function getCompanyActivities(params: { status?: string } = {}) {
  const query = new URLSearchParams();
  if (params.status) {
    query.set("status", params.status);
  }
  return djangoFetch<CompanyActivitiesPayload | null>(
    `/api/v1/company/activities/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyExpenseAnalysis(params: Record<string, string | string[] | undefined> = {}) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (Array.isArray(value)) {
      value.forEach((item) => {
        if (item) {
          query.append(key, item);
        }
      });
    } else if (value) {
      query.set(key, value);
    }
  }
  return djangoFetch<CompanyExpenseAnalysisPayload | null>(
    `/api/v1/company/reports/expenses/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanySetupForm() {
  return djangoFetch<CompanyFormPayload | null>("/api/v1/company/setup/", {}, { authenticated: true });
}

export async function getCompanyCreateForm() {
  return djangoFetch<CompanyFormPayload | null>("/api/v1/company/create/", {}, { authenticated: true });
}

export async function getCompanyFiscalSettingsForm() {
  return djangoFetch<CompanyFormPayload | null>("/api/v1/company/settings/taxes/", {}, { authenticated: true });
}

export async function getCompanyResourceList(
  resource: string,
  query?: Record<string, string | string[] | undefined>,
) {
  const params = new URLSearchParams();
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (Array.isArray(value)) {
        value.forEach((item) => {
          if (item) {
            params.append(key, item);
          }
        });
      } else if (value) {
        params.set(key, value);
      }
    }
  }
  return djangoFetch<CompanyResourceListPayload | null>(
    `/api/v1/company/resources/${resource}/${params.size ? `?${params.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyResourceForm(
  resource: string,
  query?: Record<string, string | string[] | undefined>,
) {
  const params = new URLSearchParams();
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (Array.isArray(value)) {
        value.forEach((item) => {
          if (item) {
            params.append(key, item);
          }
        });
      } else if (value) {
        params.set(key, value);
      }
    }
  }
  return djangoFetch<CompanyFormPayload | null>(
    `/api/v1/company/resources/${resource}/form/${params.size ? `?${params.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyResourceDetail(resource: string, id: string | number) {
  return djangoFetch<CompanyResourceDetailPayload | null>(
    `/api/v1/company/resources/${resource}/${id}/`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyBankReconciliation(filters?: { start?: string; end?: string }) {
  const params = new URLSearchParams();
  if (filters?.start) params.set("start", filters.start);
  if (filters?.end) params.set("end", filters.end);
  return djangoFetch<CompanyBankReconciliationPayload | null>(
    `/api/v1/company/bank-reconciliation/${params.size ? `?${params}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyScheduledRecords(params: { page?: string; pageSize?: string } = {}) {
  const query = new URLSearchParams();
  if (params.page) query.set("page", params.page);
  if (params.pageSize) query.set("page_size", params.pageSize);
  return djangoFetch<CompanyScheduledPayload | null>(
    `/api/v1/company/scheduled/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyMileageCalculator(edit?: string) {
  return djangoFetch<CompanyMileageCalculatorPayload | null>(
    `/api/v1/company/calculators/mileage/${edit ? `?edit=${encodeURIComponent(edit)}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyPayrollCalculator() {
  return djangoFetch<CompanyPayrollCalculatorPayload | null>(
    "/api/v1/company/calculators/payroll/",
    {},
    { authenticated: true },
  );
}

export async function getCompanySalaryPayment(month?: string) {
  return djangoFetch<CompanySalaryPaymentPayload | null>(
    `/api/v1/company/payroll/${month ? `?month=${encodeURIComponent(month)}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyTimesheets(month?: string) {
  const query = month ? `?month=${encodeURIComponent(month)}` : "";
  return djangoFetch<CompanyTimesheetPayload | null>(
    `/api/v1/company/timesheets/${query}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyFiscalCalculator(params: { year?: string; month?: string } = {}) {
  const query = new URLSearchParams();
  if (params.year) {
    query.set("year", params.year);
  }
  if (params.month) {
    query.set("month", params.month);
  }
  return djangoFetch<CompanyFiscalCalculatorPayload | null>(
    `/api/v1/company/calculators/fiscal/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}
