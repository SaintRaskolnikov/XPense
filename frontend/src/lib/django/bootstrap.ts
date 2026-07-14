import "server-only";

import { djangoFetch } from "@/lib/django/client";
import type {
  BootstrapPayload,
  CategoryReportRow,
  CompanyBankReconciliationPayload,
  CompanyFiscalCalculatorPayload,
  CompanyFormPayload,
  CompanyMileageCalculatorPayload,
  CompanyOverviewPayload,
  CompanyResourceDetailPayload,
  CompanyResourceListPayload,
  CompanyScheduledPayload,
  ContributionDetailPayload,
  GoalDetailPayload,
  GoalsPayload,
  IntegratedPositionPayload,
  MonthlyReportRow,
  NotificationsPayload,
  PersonalDashboardPayload,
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

export async function getPersonalDashboard(params: { start?: string; end?: string } = {}) {
  const query = new URLSearchParams();
  if (params.start) {
    query.set("start", params.start);
  }
  if (params.end) {
    query.set("end", params.end);
  }

  return djangoFetch<PersonalDashboardPayload | null>(
    `/api/v1/personal/dashboard/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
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

export async function getMonthlyReport() {
  return djangoFetch<MonthlyReportRow[] | null>("/api/v1/reports/monthly/", {}, { authenticated: true });
}

export async function getCategoryReport() {
  return djangoFetch<CategoryReportRow[] | null>("/api/v1/reports/category/", {}, { authenticated: true });
}

export async function getCompanyOverview(params: { year?: string; month?: string } = {}) {
  const query = new URLSearchParams();
  if (params.year) {
    query.set("year", params.year);
  }
  if (params.month) {
    query.set("month", params.month);
  }
  return djangoFetch<CompanyOverviewPayload | null>(
    `/api/v1/company/${query.size ? `?${query.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanySetupForm() {
  return djangoFetch<CompanyFormPayload | null>("/api/v1/company/setup/", {}, { authenticated: true });
}

export async function getCompanyFiscalSettingsForm() {
  return djangoFetch<CompanyFormPayload | null>("/api/v1/company/settings/taxes/", {}, { authenticated: true });
}

export async function getCompanyResourceList(resource: string, query?: string) {
  const params = new URLSearchParams();
  if (query) {
    params.set("q", query);
  }
  return djangoFetch<CompanyResourceListPayload | null>(
    `/api/v1/company/resources/${resource}/${params.size ? `?${params.toString()}` : ""}`,
    {},
    { authenticated: true },
  );
}

export async function getCompanyResourceForm(resource: string) {
  return djangoFetch<CompanyFormPayload | null>(
    `/api/v1/company/resources/${resource}/form/`,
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

export async function getCompanyBankReconciliation() {
  return djangoFetch<CompanyBankReconciliationPayload | null>(
    "/api/v1/company/bank-reconciliation/",
    {},
    { authenticated: true },
  );
}

export async function getCompanyScheduledRecords() {
  return djangoFetch<CompanyScheduledPayload | null>(
    "/api/v1/company/scheduled/",
    {},
    { authenticated: true },
  );
}

export async function getCompanyMileageCalculator() {
  return djangoFetch<CompanyMileageCalculatorPayload | null>(
    "/api/v1/company/calculators/mileage/",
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
