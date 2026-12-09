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
  pendingCompanyInvitations?: number;
  pendingProjectInvitations?: number;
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
  companies: Array<{ id: number; displayName: string }>;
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
  annualSummary: {
    year: number;
    income: string;
    expenses: string;
    net: string;
    transactionCount: number;
  };
  startDate: string;
  endDate: string;
  transactions: DashboardTransaction[];
  pagination: PaginationPayload;
  subscriptionWarnings: Array<{
    id: number;
    name: string;
    amount: string;
    nextDate: string | null;
  }>;
};

export type ProjectSummary = {
  budget: string;
  income: string;
  spent: string;
  remaining: string;
  taxesCharged: string;
  taxesPaid: string;
};

export type ProjectTax = {
  id: number;
  taxType: string;
  taxTypeLabel: string;
  description: string;
  entity: string;
  baseAmount: string;
  rate: string;
  amount: string;
  status: "charged" | "paid" | "cancelled";
  statusLabel: string;
  dueDate: string | null;
  paidDate: string | null;
  movementId: number | string | null;
  sourceMovementId?: number | string | null;
};

export type ProjectTransaction = {
  id: string;
  description: string;
  category: string;
  amount: string;
  baseAmount: string;
  totalAmount: string;
  taxType: string;
  taxTypeLabel: string;
  taxRate: string;
  taxAmount: string;
  signedAmount: string;
  transactionType: "add" | "expense";
  date: string;
  url: string;
};

export type ProjectMember = {
  id: number;
  username: string;
  email: string;
  role: "viewer" | "editor";
};

export type Project = {
  id: number;
  scope: "personal" | "company";
  name: string;
  description: string;
  budget: string;
  sourceAccount: string;
  sourceAccountId: number | null;
  showInMainMovements: boolean;
  status: string;
  statusLabel: string;
  startDate: string | null;
  endDate: string | null;
  summary: ProjectSummary;
  canEdit: boolean;
  canManageMembers?: boolean;
  owner?: SimpleUser;
  members?: ProjectMember[];
  availableMembers?: SimpleUser[];
  pendingInvitations?: ProjectInvitation[];
  bankAccounts?: CompanyBankAccount[];
  transactions?: ProjectTransaction[];
  records?: CompanyRecord[];
  documents?: CompanyDocument[];
  taxes?: ProjectTax[];
};

export type ProjectsPayload = {
  scope: "personal" | "company";
  profile?: CompanyProfileSummary;
  projects: Project[];
};

export type ProjectDetailPayload = {
  project: Project;
};

export type BalanceDataRow = {
  date: string;
  balance: string;
};

export type Choice = {
  code: string;
  label: string;
  defaults?: Record<string, string>;
};

export type Subscription = {
  id: number;
  name: string;
  description: string;
  category: string;
  amount: string;
  periodicity: "daily" | "weekly" | "monthly" | "annually";
  startDate: string;
  isActive: boolean;
  renewedAt: string | null;
  nextTransactionDate: string | null;
};

export type SubscriptionSummary = {
  dailySpend: string;
  weeklySpend: string;
  monthlySpend: string;
  annualSpend: string;
  totalAnnualSpend: string;
};

export type SubscriptionsPayload = {
  subscriptions: Subscription[];
  summary: SubscriptionSummary;
  categoryChoices: Choice[];
  periodicityChoices: Choice[];
};

export type SubscriptionDetailPayload = {
  subscription: Subscription;
  categoryChoices: Choice[];
  periodicityChoices: Choice[];
};

export type Goal = {
  id: number;
  name: string;
  category: string;
  description: string;
  targetAmount: string;
  currentAmount: string;
  targetDate: string;
  isCompleted: boolean;
  progressPercent: number;
  progressValue: number;
  remainingAmount: string;
  createdAt: string;
  updatedAt: string;
};

export type GoalSummary = {
  totalGoals: number;
  completedGoals: number;
  activeGoals: number;
  averageProgress: number;
  totalTargetAmount: string;
  totalCurrentAmount: string;
};

export type GoalsPayload = {
  goals: Goal[];
  summary: GoalSummary;
  categoryChoices: Choice[];
};

export type GoalDetailPayload = {
  goal: Goal;
  categoryChoices: Choice[];
};

export type InvestmentRateChange = {
  effectiveDate: string;
  annualRate: string;
};

export type InvestmentProjection = {
  asOfDate: string;
  projectionDate: string;
  projectionDays: number;
  grossInterest: string;
  estimatedFees: string;
  estimatedTax: string;
  netInterest: string;
  projectedValue: string;
  interestPaidOut: string;
  actualGain: string;
  rateSchedule: InvestmentRateChange[];
  nextRateChange: InvestmentRateChange | null;
  isIndicative: boolean;
};

export type Investment = {
  id: number;
  name: string;
  investmentType: string;
  investmentTypeLabel: string;
  entity: string;
  accountReference: string;
  initialAmount: string;
  currentValue: string;
  startDate: string;
  endDate: string | null;
  annualInterestRate: string;
  rateMode: string;
  rateModeLabel: string;
  rateSchedule: InvestmentRateChange[];
  rateVariationNote: string;
  interestCompounds: boolean;
  compoundingFrequency: string;
  compoundingFrequencyLabel: string;
  annualFeeRate: string;
  estimatedTaxRate: string;
  status: string;
  statusLabel: string;
  notes: string;
  contributions: Array<{ id: number; amount: string; date: string }>;
  projection: InvestmentProjection;
  createdAt: string;
  updatedAt: string;
};

export type InvestmentSummary = {
  totalInvestments: number;
  activeInvestments: number;
  totalInitialAmount: string;
  totalCurrentValue: string;
  totalGain: string;
  totalProjectedValue: string;
  totalNetInterest: string;
};

export type InvestmentsPayload = {
  investments: Investment[];
  pagination: PaginationPayload;
  summary: InvestmentSummary;
  investmentTypeChoices: Choice[];
  rateModeChoices: Choice[];
  compoundingFrequencyChoices: Choice[];
  statusChoices: Choice[];
};

export type InvestmentDetailPayload = Omit<InvestmentsPayload, "investments" | "pagination" | "summary"> & {
  investment: Investment;
};

export type SimpleUser = {
  id: number;
  username: string;
  email: string;
  firstName: string;
  lastName: string;
  profilePictureUrl: string;
};

export type TeamSummary = {
  id: number;
  teamCode: string;
  name: string;
  description: string;
  pictureUrl: string;
  creator: SimpleUser;
  membersCount: number;
  detailUrl: string;
  members?: SimpleUser[];
};

export type TransactionOptionsPayload = {
  categoryChoices: Choice[];
  transactionTypeChoices: Choice[];
  teams: TeamSummary[];
};

export type TransactionPayload = {
  id: string;
  transactionHash: string;
  description: string;
  amount: string;
  category: string;
  transactionType: "add" | "expense";
  date: string;
  teamId: number | null;
  teamCode: string;
  teamName: string;
  editUrl: string;
  deleteUrl: string;
};

export type TransactionDetailPayload = TransactionOptionsPayload & {
  transaction: TransactionPayload;
};

export type TransactionMutationPayload = {
  transaction: TransactionPayload;
  needsContribution: boolean;
  nextUrl: string;
};

export type SplitContribution = {
  id: number;
  transactionHash: string;
  description: string;
  category: string;
  amount: string;
  paid: boolean;
  excluded: boolean;
  user: SimpleUser;
  transactionType: "add" | "expense";
  teamName: string;
};

export type SplitContextPayload = {
  transaction: TransactionPayload;
  members: SimpleUser[];
  amountPerMember: string;
  splitModes: Choice[];
  defaultPayerId: number;
  includePayerInSplit: boolean;
  contributions: SplitContribution[];
  submitted: Record<string, string>;
};

export type SplitMutationPayload = {
  transaction: TransactionPayload;
  teamCode: string;
  contributions: SplitContribution[];
};

export type ContributionDetailPayload = {
  contribution: SplitContribution;
};

export type TeamsPayload = {
  teams: TeamSummary[];
  teamPictureChoices: string[];
};

export type TeamEditPayload = {
  team: TeamSummary;
  teamPictureChoices: string[];
};

export type TeamRelation = {
  member: SimpleUser;
  youOwe: string;
  owesYou: string;
};

export type SettlementPlanItem = {
  fromUser: SimpleUser;
  toUser: SimpleUser;
  amount: string;
};

export type SettlementHistoryItem = {
  id: number;
  anchor: string;
  fromUser: SimpleUser;
  toUser: SimpleUser;
  amount: string;
  createdAt: string;
  note: string;
  status: "pending" | "confirmed";
  confirmedAt: string | null;
  confirmedByUsername: string;
  canConfirm: boolean;
};

export type SplitRecord = {
  transaction: TransactionPayload;
  anchor: string;
  payerUsername: string;
  totalAmount: string;
  lines: Array<{
    debtor: string;
    creditor: string;
    amount: string;
    isPending: boolean;
  }>;
};

export type TeamDetailsPayload = {
  detail?: string;
  team: TeamSummary & { members: SimpleUser[] };
  memberRelations: TeamRelation[];
  totalYouOwe: string;
  totalOwesYou: string;
  myOutgoingSettlements: SettlementPlanItem[];
  myIncomingSettlements: SettlementPlanItem[];
  settlementHistory: SettlementHistoryItem[];
  settlementStoreReady: boolean;
  focusTarget: string;
  splitRecords: SplitRecord[];
};

export type NotificationsPayload = {
  activeFilter: "all" | "unread" | "expenses" | "settlements" | "invitations";
  items: Array<
    | {
        kind: "expense";
        id: number;
        createdAt: string;
        isUnread: boolean;
        teamName: string;
        teamCode: string;
        actorUsername: string;
        transactionDescription: string;
        amount: string;
        deepLink: string;
        canMarkRead: boolean;
      }
    | {
        kind: "settlement";
        id: number;
        createdAt: string;
        isUnread: boolean;
        teamName: string;
        teamCode: string;
        fromUsername: string;
        toUsername: string;
        amount: string;
        deepLink: string;
        canConfirm: boolean;
        status: "pending" | "confirmed";
        isPending: boolean;
        isIncoming: boolean;
      }
    | {
        kind: "company-invitation";
        id: number;
        createdAt: string;
        isUnread: boolean;
        profileName: string;
        invitedByUsername: string;
        accessRoleLabel: string;
        status: "pending" | "accepted" | "declined";
        canRespond: boolean;
        deepLink: string;
      }
    | {
        kind: "project-invitation";
        id: number;
        createdAt: string;
        isUnread: boolean;
        projectId: number;
        projectName: string;
        invitedByUsername: string;
        roleLabel: string;
        status: "pending" | "accepted" | "declined";
        canRespond: boolean;
        deepLink: string;
      }
  >;
  unreadExpenseCount: number;
  pendingSettlementConfirmationsCount: number;
  pendingCompanyInvitationsCount?: number;
  pendingProjectInvitationsCount?: number;
  unreadTotalCount: number;
  page: {
    number: number;
    numPages: number;
    hasNext: boolean;
    hasPrevious: boolean;
  };
};

export type ProjectInvitation = {
  id: number;
  projectId: number;
  projectName: string;
  invitedUsername: string;
  invitedIdentifier: string;
  invitedByUsername: string;
  role: "viewer" | "editor";
  roleLabel: string;
  status: "pending" | "accepted" | "declined";
  createdAt: string;
  respondedAt: string | null;
};

export type CompanyInvitation = {
  id: number;
  profileId: number;
  profileName: string;
  invitedUsername: string;
  invitedIdentifier: string;
  invitedByUsername: string;
  accessRole: string;
  accessRoleLabel: string;
  status: "pending" | "accepted" | "declined";
  createdAt: string;
  respondedAt: string | null;
};

export type ProfilePayload = {
  user: AppUser & { nif: string };
  profilePictureChoices: string[];
  languageChoices: Choice[];
  companyInvitations?: CompanyInvitation[];
};

export type IntegratedPositionPayload = {
  year: number;
  totalIncome: string;
  totalExpense: string;
  profit: string;
  profitRatio: number;
};

export type MonthlyReportRow = {
  month: string;
  income: string;
  expense: string;
};

export type CategoryReportRow = {
  category: string;
  expense: string;
};

export type CompanyProfileSummary = {
  id: number;
  displayName: string;
  nipc: string;
  vatPeriodicity: string;
  monthlyDocumentStatus: string;
  access: {
    canManageMembers: boolean;
    canManageProfile: boolean;
    canManageRecords: boolean;
    canManageDocuments: boolean;
    canManagePayroll: boolean;
    canViewReports: boolean;
    isOwner: boolean;
  };
};

export type CompanyStat = {
  label: string;
  value: string;
  secondaryValue?: string;
  icon?: string;
  isCount?: boolean;
};

export type CompanyResourceMeta = {
  slug: string;
  title: string;
  singular: string;
  count?: number;
  url?: string;
};

export type CompanyItem = {
  id: number;
  title: string;
  subtitle: string;
  amount: string;
  createdAt: string | null;
  updatedAt: string | null;
  isActive: boolean;
  chips?: string[];
  amountTone?: "positive" | "negative" | "neutral";
  isSettlementMovement?: boolean;
};

export type CompanyMissingDocumentRecord = {
  id: number;
  description: string;
  recordType: string;
  recordTypeLabel: string;
  category: string;
  issueDate: string | null;
  counterparty: string;
  amountWithoutVat: string;
  vatAmount: string;
  withholdingAmount: string;
  totalAmount: string;
  paymentStatus: string;
  paymentStatusLabel: string;
  url: string;
  addDocumentUrl: string;
  label: string;
};

export type CompanyListFilter = {
  name: string;
  label: string;
  selected: string;
  emptyLabel: string;
  type?: "select" | "date";
  options: Choice[];
};

export type CompanyBulkField = {
  name: string;
  label: string;
  emptyLabel: string;
  options: Choice[];
};

export type PaginationPayload = {
  page: number;
  pageSize: number;
  numPages: number;
  total: number;
  hasNext: boolean;
  hasPrevious: boolean;
  nextPage: number | null;
  previousPage: number | null;
};

export type CompanyOverviewPayload = {
  profile: CompanyProfileSummary | null;
  needsSetup: boolean;
  serviceReceivables?: { count: number; unknownCount: number; knownOutstanding: string } | null;
  serviceActions?: {
    unbilled: Array<{ id: number; counterparty: string; date: string; page: number; knownAmount: string; unknown: boolean }>;
    invoices: Array<{ id: number; counterpartyId: number; counterparty: string; reference: string; issueDate: string; net: string; paymentStatus: "unpaid" | "partial" | "paid"; remaining: string | null; recordId: number | null; needsServiceKind?: boolean; needsRemainingBeforePayment?: boolean }>;
  } | null;
  mileageDebts?: Array<{ id: number; employee: string; description: string; outstanding: string | null; url: string }>;
  period?: {
    year: number;
    month: number;
    start: string;
    end: string;
    label: string;
  };
  bankBalance?: string;
  employeeReimbursementTotal?: string;
  employeeReimbursementUnknownCount?: number;
  pendingIncomeRecords?: CompanyRecord[];
  pendingPaymentRecords?: CompanyRecord[];
  stats?: CompanyStat[];
  annualStats?: CompanyStat[];
  fiscalSettings?: Record<string, string>;
  resources: CompanyResourceMeta[];
  alerts?: {
    missingDocumentsCount: number;
    missingDocumentRecords?: CompanyMissingDocumentRecord[];
    criticalObligations: CompanyObligation[];
    activityLateCount: number;
    activityDueCount: number;
    toReconcileCount: number;
    scheduledRecordsCount: number;
    employeeBalances: Array<{
      employee: string;
      total: string;
      expenses: Array<{ id: number; description: string; outstanding: string; url: string }>;
    }>;
  };
  bankAccounts?: CompanyBankAccount[];
  recentRecords?: CompanyRecord[];
  recentRecordsPagination?: PaginationPayload;
  scheduledRecords?: CompanyRecord[];
  upcomingObligations?: CompanyObligation[];
  activityPreview?: CompanyActivity[];
  expenseBreakdown?: CompanyExpenseBreakdown;
  fiscalPeriodSummary?: CompanyFiscalPeriodSummary;
};

export type CompanyDashboardDetails = Pick<CompanyOverviewPayload,
  "stats" | "period" | "annualStats" | "recentRecords" | "recentRecordsPagination" | "fiscalPeriodSummary" | "bankAccounts"
>;

export type CompanyRecord = {
  id: number;
  title: string;
  description: string;
  recordType: string;
  recordTypeLabel: string;
  category: string;
  costCenter: string;
  issueDate: string | null;
  dueDate: string | null;
  paymentDate: string | null;
  counterparty: string;
  counterpartyTaxId?: string;
  bankAccount: string;
  bankAccountId?: number | null;
  payerEmployee?: string;
  isReimbursementCorrection?: boolean;
  documentId: number | null;
  projectId?: number | null;
  projectName?: string;
  paymentStatus: string;
  paymentStatusLabel: string;
  canMarkPaid?: boolean;
  outstandingAmount?: string | null;
  accountingStatus: string;
  accountingStatusLabel: string;
  amountWithoutVat: string;
  vatAmount: string;
  withholdingAmount: string;
  totalAmount: string;
  displayAmount: string | null;
  isSettlementMovement: boolean;
  isScheduled: boolean;
  scheduledFor: string | null;
  isReconciled: boolean;
  fiscalBreakdown: Record<string, unknown>;
  url: string;
};

export type CompanyDocument = {
  id: number;
  title: string;
  documentType: string;
  documentTypeLabel: string;
  category: string;
  counterparty: string;
  issueDate: string | null;
  invoiceNumber: string;
  extractedSupplierNif: string;
  extractedTotal: string;
  status: string;
  statusLabel: string;
  accountingStatus: string;
  accountingStatusLabel: string;
  workspace: string;
  sourceUrl?: string;
  projectId?: number | null;
  projectName?: string;
  url: string;
};

export type CompanyBankAccount = {
  id: number;
  label: string;
  bankName: string;
  iban: string;
  currentBalance: string;
  isDefault: boolean;
  url: string;
};

export type CompanyObligation = {
  id: number;
  title: string;
  type: string;
  typeLabel: string;
  dueDate: string | null;
  status: string;
  statusLabel: string;
  estimatedAmount: string;
  finalAmount: string;
  amountToPay: string;
  paymentRecordId: number | null;
  paymentRecordUrl: string;
  calculationKey: string;
  paymentEntity: string;
  responsibleParty: string;
  calculationBasis: string;
  legalReference: string;
  url: string;
};

export type CompanyFiscalComponent = {
  key: string;
  label: string;
  baseAmount: string;
  rate: string;
  amount: string;
  entity: string;
  responsibleParty: string;
  notes: string;
  direction: "payable" | "credit" | "neutral";
};

export type CompanyFiscalCalculationResult = {
  kind: string;
  recordType?: string;
  serviceKind?: string;
  vatTreatment?: string;
  amountWithoutVat?: string;
  vatRate?: string;
  vatAmount?: string;
  withholdingRate?: string;
  withholdingAmount?: string;
  cashAmount?: string;
  taxableBase?: string;
  employeeSocialSecurityAmount?: string;
  employerSocialSecurityAmount?: string;
  socialSecurityTotal?: string;
  netPaymentAmount?: string;
  totalCompanyCost?: string;
  taxableProfit?: string;
  baseAmount?: string;
  rate?: string;
  totalAmount?: string;
  components: CompanyFiscalComponent[];
  relatedCalculations?: CompanyFiscalCalculationResult[];
  assumptions?: Record<string, unknown>;
};

export type CompanyFiscalPeriodSummary = {
  period: {
    year: number;
    month: number;
    start: string;
    end: string;
  };
  summary: {
    vatOutput: string;
    vatInput: string;
    vatNetPayable: string;
    vatCredit: string;
    withholdingPayable: string;
    withholdingCredit: string;
    socialSecurityPayable: string;
    autonomousTaxationPrivateKm: string;
    annualTaxableProfitEstimate: string;
    annualIrcEstimate: string;
  };
  obligations: Array<{
    key: string;
    label: string;
    amount: string;
    creditAmount: string;
    entity: string;
    responsibleParty: string;
    notes: string;
  }>;
  ircEstimate: CompanyFiscalCalculationResult;
  assumptions: Record<string, unknown>;
};

export type CompanyFiscalCalculatorPayload = {
  profile: CompanyProfileSummary;
  settings: Record<string, unknown>;
  periodSummary: CompanyFiscalPeriodSummary;
  recentRecords: CompanyRecord[];
  calculatorKinds: Choice[];
};

export type CompanyFiscalCalculationResponse = {
  result: CompanyFiscalCalculationResult;
};

export type CompanyFiscalSeedResponse = {
  createdCount: number;
  obligations: CompanyObligation[];
  periodSummary: CompanyFiscalPeriodSummary;
  detail?: string;
};

export type CompanyActivity = {
  id: number;
  summary: string;
  activityType: string;
  activityTypeLabel: string;
  targetType: string;
  targetId: number;
  dueDate: string | null;
  status: string;
  statusLabel: string;
  assignedTo: string;
  isLate: boolean;
  url: string;
};

export type CompanyActivitiesPayload = {
  profile: CompanyProfileSummary;
  selectedStatus: string;
  statusChoices: Choice[];
  counts: {
    open: number;
    late: number;
    done: number;
    cancelled: number;
  };
  activities: CompanyActivity[];
  emptyMessage: string;
};

export type CompanyExpenseBreakdown = {
  total: string;
  category_rows: Array<{ label: string; value: string; percent: number; query_name: string; query_value: string }>;
  service_rows: Array<{ label: string; value: string; percent: number; query_name: string; query_value: string }>;
  type_rows: Array<{ label: string; value: string; percent: number; query_name: string; query_value: string }>;
};

export type CompanyExpenseAnalysisRow = {
  id: number;
  url: string;
  date: string | null;
  description: string;
  recordType: string;
  recordTypeLabel: string;
  category: string;
  costCenter: string;
  serviceKind: string;
  serviceKindLabel: string;
  entity: string;
  worker: string;
  paymentStatus: string;
  paymentStatusLabel: string;
  amount: string;
  amountValue: string;
  excluded: boolean;
};

export type CompanyAnalysisGroupRow = {
  label: string;
  value: string;
  percent: number;
};

export type CompanyExpenseAnalysisPayload = {
  profile: CompanyProfileSummary;
  language: string;
  period: {
    startDate: string;
    endDate: string;
  };
  rows: CompanyExpenseAnalysisRow[];
  summary: {
    total: string;
    count: number;
    excluded_count: number;
    excluded_total: string;
    income_total: string;
    income_total_value: string;
    income_ratio: string;
    income_ratio_bar: number;
  };
  analysisGroups: {
    category: CompanyAnalysisGroupRow[];
    recordType: CompanyAnalysisGroupRow[];
    entity: CompanyAnalysisGroupRow[];
    worker: CompanyAnalysisGroupRow[];
  };
  choices: {
    recordTypes: Choice[];
    categories: Choice[];
    costCenters: Choice[];
    serviceKinds: Choice[];
    paymentStatuses: Choice[];
    counterparties: Choice[];
    employees: Choice[];
  };
  filters: {
    recordTypes: string[];
    categories: string[];
    costCenters: string[];
    serviceKinds: string[];
    paymentStatuses: string[];
    counterparties: string[];
    employees: string[];
    excludedIds: string[];
    loadedSavedViewId: string;
  };
  savedViews: Array<{
    id: number;
    name: string;
    isDefault: boolean;
    dateRangeMode: string;
  }>;
};

export type CompanyQrScanPayload = {
  record: CompanyRecord | null;
  document: CompanyDocument;
  language: string;
  nextUrl: string;
};

export type CompanyQrPayerOptions = {
  accounts: Choice[];
  employees: Choice[];
};

export type CompanyBankLine = {
  id: number;
  label: string;
  reference: string;
  transactionDate: string | null;
  amount: string;
  absoluteAmount: string;
  isInflow: boolean;
  bankAccount: string;
  status: "unmatched" | "matched" | "ignored";
  matchedRecord: CompanyRecord | null;
  matchedSettlement: { index: number; date: string; amount: string; movementId: number | null } | null;
  allocations?: Array<{ recordId: number; description: string; amount: string }>;
};

export type CompanyBankReconciliationPayload = {
  profile: CompanyProfileSummary;
  bankAccounts: CompanyBankAccount[];
  unmatchedCount: number;
  matchedCount: number;
  ignoredCount: number;
  pendingRecords: CompanyRecord[];
  lineRows: Array<{
    line: CompanyBankLine;
    candidates: Array<{ record: CompanyRecord; score: number; settlement: { index: number; date: string; amount: string; movementId: number | null } | null }>;
  }>;
  matchedLines: CompanyBankLine[];
  message?: string;
};

export type PersonalBankStatementPayload = {
  categoryChoices: Choice[];
  lines: Array<{
    id: number;
    label: string;
    reference: string;
    transactionDate: string | null;
    amount: string;
    absoluteAmount: string;
    isInflow: boolean;
    status: "unmatched" | "matched" | "ignored";
    allocatedAmount: string;
    remainingAmount: string;
    transactions: Array<{ id: string; description: string; amount: string }>;
  }>;
  message?: string;
};

export type CompanyScheduledPayload = {
  profile?: CompanyProfileSummary;
  records?: CompanyRecord[];
  pagination?: PaginationPayload;
  projectedDelta?: string;
  bankAccounts?: CompanyBankAccount[];
  executedCount?: number;
  skippedCount?: number;
};

export type CompanyField = {
  name: string;
  label: string;
  type: "text" | "number" | "date" | "url" | "textarea" | "select" | "multiselect" | "checkbox" | "file";
  required: boolean;
  value: string | string[] | boolean;
  choices: Choice[];
  helpText: string;
};

export type CompanyFormPayload = {
  profile: CompanyProfileSummary | null;
  resource?: CompanyResourceMeta;
  fields: CompanyField[];
  repeatedFrom?: { id: number; title: string };
  missingDocumentRecords?: CompanyMissingDocumentRecord[];
  selectedMissingRecordId?: number | null;
  existingDocuments?: CompanyDocumentOption[];
};

export type CompanyDocumentOption = {
  id: number;
  title: string;
  documentType: string;
  issueDate: string | null;
  invoiceNumber: string;
  extractedTotal: string;
  extractedBase: string;
  extractedVat: string;
  extractedWithholding: string;
  url: string;
};

export type CompanyResourceListPayload = {
  profile: CompanyProfileSummary;
  resource: CompanyResourceMeta;
  items: CompanyItem[];
  query: string;
  filters: CompanyListFilter[];
  bulkFields: CompanyBulkField[];
  bulkDeleteEnabled: boolean;
  bulkDeleteConfirm: string;
  bulkPayEnabled?: boolean;
  emptyMessage: string;
  pagination: PaginationPayload;
  summary?: {
    total: string;
    incoming: string;
    outgoing: string;
    net: string;
    unknownCount: number;
  } | null;
  pendingInvitations?: CompanyInvitation[];
};

export type CompanyResourceDetailPayload = CompanyFormPayload & {
  resource: CompanyResourceMeta;
  item: CompanyItem;
  documentLinking?: CompanyDocumentLinkingPayload;
  attachedDocument?: { title: string; url: string; externalUrl: string; downloadUrl: string };
  payment?: CompanyTaxObligationPaymentPayload;
  missingDocumentUrl?: string;
  isReimbursementPayment?: boolean;
  isQrInvoice?: boolean;
  isQrWithholding?: boolean;
  isSettlementMovement?: boolean;
  mergedIntoUrl?: string | null;
  mergeAudit?: { originalStatus: string; reversedAmount: string; account: string; at: string | null; actor: string } | null;
  mergedRecords?: Array<{ id: number; url: string; description: string }>;
  settlementSourceUrl?: string;
  settlementSummary?: { original: string; remaining: string; previouslySettled: string; payments: Array<{ id: number; date: string | null; amount: string; account: string; url: string }> } | null;
  sourceRecordUrl?: string;
  sourceExpenseUrl?: string;
  serviceReceipts?: Array<{ id: number; serviceId: number; date: string; entity: string; amount: string }>;
  reimbursement?: {
    employee: string;
    outstanding: string;
    canPay: boolean;
    bankAccounts: CompanyBankAccount[];
    payments: Array<{ id: number; amount: string; date: string; account: string; reference: string; actor: string; url: string; correction: { reason: string; actor: string; at: string } | null }>;
  };
  audit?: Array<{ action: string; at: string; actor: string; snapshot: Record<string, unknown> }>;
};

export type CompanyTaxObligationPaymentPayload = {
  status: string;
  amount: string;
  canPay: boolean;
  bankAccounts: CompanyBankAccount[];
  paymentRecord: CompanyRecord | null;
};

export type CompanyDocumentLinkingPayload = {
  downloadUrl: string;
  externalUrl: string;
  records: Array<{ id: number; label: string }>;
  obligations: Array<{ id: number; label: string }>;
};

export type CompanyMileageOptionPayload = {
  employees: Array<{ id: number; label: string }>;
  vehicles: Array<{ id: number; label: string; plate: string; defaultRatePerKm: string }>;
  defaultRatePerKm: string;
};

export type CompanyMileageContext = {
  empty: boolean;
  primary: { label: string; value: string; note: string };
  summary: Array<{ label: string; value: string; note: string }>;
  sections: Array<{ icon: string; title: string; rows: Array<{ label: string; primary: string; secondary: string }> }>;
  recent_title: string;
  recent_trips: Array<{ id: number; label: string; date: string; detail: string; meta: string; primary: string; secondary: string; canEdit: boolean }>;
  empty_title: string;
  empty_note: string;
  setup: Array<{ icon: string; label: string; value: number; url: string }>;
};

export type CompanyMileagePayload = {
  id: number;
  employee: string;
  employeeId: number;
  vehicle: string;
  vehicleId: number;
  tripDate: string | null;
  origin: string;
  destination: string;
  purpose: string;
  kilometers: string;
  ratePerKm: string;
  totalAmount: string;
  bankAccountId: number | null;
  record: CompanyRecord | null;
};

export type CompanyMileageCalculatorPayload = {
  profile: CompanyProfileSummary;
  fields: CompanyField[];
  options: CompanyMileageOptionPayload;
  exportEmployees: Array<{ id: number; label: string }>;
  context: CompanyMileageContext;
  employeesCount: number;
  vehiclesCount: number;
  language: string;
  editingMileage: CompanyMileagePayload | null;
  trips: Array<CompanyMileagePayload & { canEdit: boolean }>;
};

export type CompanyMileageMutationPayload = {
  mileage: CompanyMileagePayload;
  record: CompanyRecord | null;
  nextUrl: string;
};

export type CompanyMileageGenerationPayload = {
  detail: string;
  createdCount: number;
  totalAmount: string;
};

export type CompanyPayrollResult = {
  taxableBase: string;
  employeeSocialSecurityAmount: string;
  employerSocialSecurityAmount: string;
  withholdingAmount: string;
  netPaymentAmount: string;
  totalCompanyCost: string;
  socialSecurityTotal: string;
};

export type CompanyPayrollCalculation = {
  id: number;
  employee: string;
  employeeId: number | null;
  paymentKind: string;
  paymentKindLabel: string;
  periodMonth: string | null;
  grossAmount: string;
  taxableAllowances: string;
  nonTaxableAllowances: string;
  employeeSocialSecurityRate: string;
  employerSocialSecurityRate: string;
  withholdingRate: string;
  employeeSocialSecurityAmount: string;
  employerSocialSecurityAmount: string;
  withholdingAmount: string;
  netPaymentAmount: string;
  totalCompanyCost: string;
  dueDate: string | null;
  bankAccountId: number | null;
  scheduledRecordIds: number[];
};

export type CompanyPayrollContext = {
  employeesCount: number;
  bankAccountsCount: number;
  scheduledCount: number;
  recent: CompanyPayrollCalculation[];
  emptyTitle: string;
  emptyNote: string;
};

export type CompanyPayrollCalculatorPayload = {
  profile: CompanyProfileSummary;
  fields: CompanyField[];
  context: CompanyPayrollContext;
};

export type CompanySalaryEmployee = {
  id: number;
  name: string;
  role: string;
  defaultGrossSalary: string;
  payBasis: string;
  dailyHours: string;
  weeklyHours: string;
  contractualMonthlyHours: string;
  hourlyRate: string;
  hourlyMonthlyGross: string;
  subjectToSocialSecurity: boolean;
  employeeSocialSecurityRate: string;
  employerSocialSecurityRate: string;
  netPaymentAmount: string;
  unpaidOvertimeMinutes: number;
  unpaidOvertimeAmount: string;
  status: "available" | "paid" | "overtime_pending";
};

export type CompanySalaryPaymentPayload = {
  profile: CompanyProfileSummary;
  period: string;
  periodLabel: string;
  employees: CompanySalaryEmployee[];
  bankAccount: CompanyBankAccount | null;
  bankAccountsUrl: string;
  canPay: boolean;
  overtimePolicies: Choice[];
  translations: { defaultBankLabel: string };
};

export type CompanyTimesheetBreakdown = {
  category: string;
  minutes: number;
  hourlyRate: string;
  premiumRate: string;
  amount: string;
  startedAt: string;
  endedAt: string;
};

export type CompanyTimesheetEntry = {
  id: number;
  employeeId: number;
  employee: string;
  workEntity: string;
  startedAt: string;
  endedAt: string;
  status: string;
  durationMinutes: number;
  overtimeMinutes: number;
  paidMinutes: number;
  unpaidMinutes: number;
  unpaidAmount: string;
  breakdown: CompanyTimesheetBreakdown[];
  notes: string;
};

export type CompanyTimesheetPayload = {
  profile: CompanyProfileSummary;
  period: string;
  periodLabel: string;
  employees: Array<{
    id: number;
    name: string;
    payBasis: string;
    monthlyHours: string;
    dailyHours: string;
    weeklyHours: string;
    hourlyRate: string;
  }>;
  entries: CompanyTimesheetEntry[];
  rules: Record<string, unknown>;
  statusChoices: Choice[];
};

export type CompanySalaryPaymentMutationPayload = {
  calculation: CompanyPayrollCalculation;
  record: CompanyRecord;
  detail: string;
  nextUrl: string;
};

export type CompanyPayrollMutationPayload = {
  result: CompanyPayrollResult;
  calculation: CompanyPayrollCalculation;
  context: CompanyPayrollContext;
  nextUrl: string;
  detail?: string;
};
