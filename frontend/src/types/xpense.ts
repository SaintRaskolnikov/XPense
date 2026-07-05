export type AppUser = {
  id: number;
  username: string;
  email: string;
  firstName: string;
  lastName: string;
  language: "en" | "pt" | "de" | "fr";
  profilePictureUrl: string;
  isStaff: boolean;
};

export type NotificationsSummary = {
  teamNotificationsUnreadCount: number;
  unreadExpenseAlerts: number;
  pendingSettlementConfirmations: number;
};

export type CompanyAccess = {
  profileId: number;
  displayName: string;
  isOwner: boolean;
  role: string;
  canManageMembers: boolean;
  canManageProfile: boolean;
  canManageRecords: boolean;
  canManageDocuments: boolean;
  canManagePayroll: boolean;
  canViewReports: boolean;
} | null;

export type BootstrapPayload = {
  user: AppUser;
  notifications: NotificationsSummary;
  companyAccess: CompanyAccess;
  translations: Record<string, string>;
};

export type DashboardTransaction = {
  id: string;
  kind: "transaction" | "contribution";
  description: string;
  category: string;
  amount: string;
  signedAmount: string;
  transactionType: "add" | "expense";
  date: string;
  teamName: string;
  editUrl: string | null;
  deleteUrl: string | null;
};

export type PersonalDashboardPayload = {
  currentBalance: string;
  startDate: string;
  endDate: string;
  transactions: DashboardTransaction[];
  subscriptionWarnings: Array<{
    id: number;
    name: string;
    amount: string;
    nextDate: string | null;
  }>;
};
