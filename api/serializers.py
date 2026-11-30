from rest_framework import serializers


class UserSummarySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    email = serializers.EmailField(allow_blank=True)
    firstName = serializers.CharField(allow_blank=True)
    lastName = serializers.CharField(allow_blank=True)
    language = serializers.CharField()
    profilePictureUrl = serializers.URLField(allow_blank=True)
    isStaff = serializers.BooleanField()


class NotificationsSummarySerializer(serializers.Serializer):
    teamNotificationsUnreadCount = serializers.IntegerField()
    unreadExpenseAlerts = serializers.IntegerField()
    pendingSettlementConfirmations = serializers.IntegerField()


class CompanyAccessSerializer(serializers.Serializer):
    profileId = serializers.IntegerField()
    displayName = serializers.CharField()
    isOwner = serializers.BooleanField()
    role = serializers.CharField()
    canManageMembers = serializers.BooleanField()
    canManageProfile = serializers.BooleanField()
    canManageRecords = serializers.BooleanField()
    canManageDocuments = serializers.BooleanField()
    canManagePayroll = serializers.BooleanField()
    canViewReports = serializers.BooleanField()


class BootstrapSerializer(serializers.Serializer):
    user = UserSummarySerializer()
    notifications = NotificationsSummarySerializer()
    companyAccess = CompanyAccessSerializer(allow_null=True)
    companies = serializers.ListField(child=serializers.DictField())
    translations = serializers.DictField(child=serializers.CharField())


class DashboardTransactionSerializer(serializers.Serializer):
    id = serializers.CharField()
    kind = serializers.ChoiceField(choices=["transaction", "contribution"])
    description = serializers.CharField()
    category = serializers.CharField()
    amount = serializers.CharField()
    signedAmount = serializers.CharField()
    transactionType = serializers.ChoiceField(choices=["add", "expense"])
    date = serializers.CharField()
    teamName = serializers.CharField(allow_blank=True)
    editUrl = serializers.CharField(allow_null=True)
    deleteUrl = serializers.CharField(allow_null=True)


class PersonalDashboardSerializer(serializers.Serializer):
    currentBalance = serializers.CharField()
    startDate = serializers.CharField()
    endDate = serializers.CharField()
    transactions = DashboardTransactionSerializer(many=True)
    pagination = serializers.DictField()
    subscriptionWarnings = serializers.ListField()


class ChoiceSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()


class SubscriptionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    category = serializers.CharField()
    amount = serializers.CharField()
    periodicity = serializers.CharField()
    startDate = serializers.CharField()
    isActive = serializers.BooleanField()
    renewedAt = serializers.CharField(allow_null=True)
    nextTransactionDate = serializers.CharField(allow_null=True)


class SubscriptionSummarySerializer(serializers.Serializer):
    dailySpend = serializers.CharField()
    weeklySpend = serializers.CharField()
    monthlySpend = serializers.CharField()
    annualSpend = serializers.CharField()
    totalAnnualSpend = serializers.CharField()


class SubscriptionsPayloadSerializer(serializers.Serializer):
    subscriptions = SubscriptionSerializer(many=True)
    summary = SubscriptionSummarySerializer()
    categoryChoices = ChoiceSerializer(many=True)
    periodicityChoices = ChoiceSerializer(many=True)


class GoalSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    category = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    targetAmount = serializers.CharField()
    currentAmount = serializers.CharField()
    targetDate = serializers.CharField()
    isCompleted = serializers.BooleanField()
    progressPercent = serializers.FloatField()
    progressValue = serializers.FloatField()
    remainingAmount = serializers.CharField()
    createdAt = serializers.CharField()
    updatedAt = serializers.CharField()


class GoalSummarySerializer(serializers.Serializer):
    totalGoals = serializers.IntegerField()
    completedGoals = serializers.IntegerField()
    activeGoals = serializers.IntegerField()
    averageProgress = serializers.FloatField()
    totalTargetAmount = serializers.CharField()
    totalCurrentAmount = serializers.CharField()


class GoalsPayloadSerializer(serializers.Serializer):
    goals = GoalSerializer(many=True)
    summary = GoalSummarySerializer()
    categoryChoices = ChoiceSerializer(many=True)


class InvestmentRateChangeSerializer(serializers.Serializer):
    effectiveDate = serializers.CharField()
    annualRate = serializers.CharField()


class InvestmentProjectionSerializer(serializers.Serializer):
    asOfDate = serializers.CharField()
    projectionDate = serializers.CharField()
    projectionDays = serializers.IntegerField()
    grossInterest = serializers.CharField()
    estimatedFees = serializers.CharField()
    estimatedTax = serializers.CharField()
    netInterest = serializers.CharField()
    projectedValue = serializers.CharField()
    interestPaidOut = serializers.CharField()
    actualGain = serializers.CharField()
    rateSchedule = InvestmentRateChangeSerializer(many=True)
    nextRateChange = InvestmentRateChangeSerializer(allow_null=True)
    isIndicative = serializers.BooleanField()


class InvestmentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    investmentType = serializers.CharField()
    investmentTypeLabel = serializers.CharField()
    entity = serializers.CharField()
    accountReference = serializers.CharField(allow_blank=True)
    initialAmount = serializers.CharField()
    currentValue = serializers.CharField()
    startDate = serializers.CharField()
    endDate = serializers.CharField(allow_null=True)
    annualInterestRate = serializers.CharField()
    rateMode = serializers.CharField()
    rateModeLabel = serializers.CharField()
    rateSchedule = InvestmentRateChangeSerializer(many=True)
    rateVariationNote = serializers.CharField(allow_blank=True)
    interestCompounds = serializers.BooleanField()
    compoundingFrequency = serializers.CharField()
    compoundingFrequencyLabel = serializers.CharField()
    annualFeeRate = serializers.CharField()
    estimatedTaxRate = serializers.CharField()
    status = serializers.CharField()
    statusLabel = serializers.CharField()
    notes = serializers.CharField(allow_blank=True)
    projection = InvestmentProjectionSerializer()
    createdAt = serializers.CharField()
    updatedAt = serializers.CharField()


class InvestmentSummarySerializer(serializers.Serializer):
    totalInvestments = serializers.IntegerField()
    activeInvestments = serializers.IntegerField()
    totalInitialAmount = serializers.CharField()
    totalCurrentValue = serializers.CharField()
    totalGain = serializers.CharField()
    totalProjectedValue = serializers.CharField()
    totalNetInterest = serializers.CharField()


class InvestmentsPayloadSerializer(serializers.Serializer):
    investments = InvestmentSerializer(many=True)
    pagination = serializers.DictField()
    summary = InvestmentSummarySerializer()
    investmentTypeChoices = ChoiceSerializer(many=True)
    rateModeChoices = ChoiceSerializer(many=True)
    compoundingFrequencyChoices = ChoiceSerializer(many=True)
    statusChoices = ChoiceSerializer(many=True)
