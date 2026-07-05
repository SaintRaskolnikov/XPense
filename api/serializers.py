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
    subscriptionWarnings = serializers.ListField()
