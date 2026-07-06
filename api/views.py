import json
import os
from datetime import datetime, timedelta
from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction as db_transaction
from django.db.models import DecimalField, Prefetch, Q, Sum
from django.db.models.functions import Coalesce, ExtractMonth, TruncDate
from django.db.utils import OperationalError, ProgrammingError
from django.shortcuts import get_object_or_404
from django.middleware.csrf import get_token
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.timezone import make_aware, now
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.views import APIView

from XPense.context_processors import load_translations
from tracker.models import (
    CompanyBankAccount,
    CompanyCounterparty,
    CompanyDocument,
    CompanyEmployee,
    CompanyExpenseCategoryRule,
    CompanyFinancialRecord,
    CompanyFiscalSettings,
    CompanyMembership,
    CompanyProfile,
    CompanyTaxObligation,
    CompanyVehicle,
    Contribution,
    Goals,
    Subscription,
    TeamExpenseAlert,
    TeamSettlement,
    Transaction,
)
from tracker.forms import (
    CompanyBankAccountForm,
    CompanyCounterpartyForm,
    CompanyDocumentForm,
    CompanyEmployeeForm,
    CompanyExpenseCategoryRuleForm,
    CompanyFinancialRecordForm,
    CompanyFiscalSettingsForm,
    CompanyMembershipForm,
    CompanyProfileForm,
    CompanyTaxObligationForm,
    CompanyVehicleForm,
    GoalForm,
    SubscriptionForm,
    TransactionForm,
)
from tracker.views import (
    allocate_weighted_amount,
    as_money as decimal_money,
    build_member_relations_for_user,
    build_settlement_plan,
    build_team_debt_snapshot,
    company_access_context,
    delete_company_instances,
    get_company_fiscal_settings,
    get_user_company_profile,
    model_table_exists,
    normalize_split_mode,
    parse_decimal_input,
    parse_non_negative_number,
    settlement_storage_ready,
)
from user.forms import ChangePasswordForm, CustomUserCreationForm, EditProfileForm, JoinTeamForm, TeamCreateForm
from user.models import Team
from user.views import get_profile_pictures

from .schemas import HEALTH_EXAMPLE
from .serializers import (
    BootstrapSerializer,
    GoalsPayloadSerializer,
    PersonalDashboardSerializer,
    SubscriptionsPayloadSerializer,
)

ZERO = Decimal("0.00")


def coalesced_sum(field_name, **kwargs):
    return Coalesce(
        Sum(field_name, **kwargs),
        ZERO,
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )


def money(value):
    return f"{Decimal(value or ZERO).quantize(Decimal('0.01')):.2f}"


def form_error_payload(form):
    errors = {
        field: [error["message"] for error in values]
        for field, values in form.errors.get_json_data().items()
    }
    non_field_errors = errors.pop("__all__", [])
    return {
        "detail": " ".join(non_field_errors) if non_field_errors else "Please correct the highlighted fields.",
        "errors": errors,
    }


def user_payload(user):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email or "",
        "firstName": user.first_name or "",
        "lastName": user.last_name or "",
        "language": getattr(user, "language", "en") or "en",
        "profilePictureUrl": getattr(user, "profile_picture_url", "") or "",
        "isStaff": user.is_staff,
    }


def notification_summary(user):
    unread_expense_alerts = 0
    pending_settlement_confirmations = 0
    try:
        unread_expense_alerts = TeamExpenseAlert.objects.filter(
            recipient=user,
            is_read=False,
        ).count()
        pending_settlement_confirmations = TeamSettlement.objects.filter(
            to_user=user,
            status=TeamSettlement.STATUS_PENDING,
        ).count()
    except Exception:
        unread_expense_alerts = 0
        pending_settlement_confirmations = 0

    return {
        "teamNotificationsUnreadCount": unread_expense_alerts + pending_settlement_confirmations,
        "unreadExpenseAlerts": unread_expense_alerts,
        "pendingSettlementConfirmations": pending_settlement_confirmations,
    }


def company_access(user):
    profile = CompanyProfile.objects.filter(owner=user).first()
    if profile:
        return {
            "profileId": profile.id,
            "displayName": profile.display_name,
            "isOwner": True,
            "role": "owner",
            "canManageMembers": True,
            "canManageProfile": True,
            "canManageRecords": True,
            "canManageDocuments": True,
            "canManagePayroll": True,
            "canViewReports": True,
        }

    membership = (
        CompanyMembership.objects
        .filter(user=user, is_active=True)
        .select_related("profile")
        .order_by("created_at")
        .first()
    )
    if not membership:
        return None

    return {
        "profileId": membership.profile_id,
        "displayName": membership.profile.display_name,
        "isOwner": False,
        "role": membership.access_role,
        "canManageMembers": membership.has_permission("can_manage_members"),
        "canManageProfile": membership.has_permission("can_manage_profile"),
        "canManageRecords": membership.has_permission("can_manage_records"),
        "canManageDocuments": membership.has_permission("can_manage_documents"),
        "canManagePayroll": membership.has_permission("can_manage_payroll"),
        "canViewReports": membership.has_permission("can_view_reports"),
    }


def translations_for_language(language):
    language = language if language in {"en", "pt", "de", "fr"} else "en"
    try:
        return language, load_translations(language)
    except Exception:
        return "en", load_translations("en")


def category_choices_for_language(language):
    language = language if language in {"en", "pt", "de", "fr"} else "en"
    choices_path = os.path.join(settings.BASE_DIR, "locale", language, "choices", "category.json")
    try:
        with open(choices_path, "r", encoding="utf-8") as choices_file:
            return json.load(choices_file)
    except Exception:
        return []


def choice_payload(choices):
    return [
        {"code": value, "label": label}
        for value, label in choices
    ]


def category_choice_payload(language):
    choices = category_choices_for_language(language)
    if choices and isinstance(choices[0], dict):
        return [
            {
                "code": item.get("code", ""),
                "label": item.get("description", item.get("code", "")),
            }
            for item in choices
        ]
    return choice_payload(choices)


def raw_form_payload(request):
    payload = request.data.copy()
    for checkbox_name in ("is_active", "is_completed"):
        if checkbox_name not in payload:
            continue
        value = payload.get(checkbox_name)
        if isinstance(value, bool):
            continue
        payload[checkbox_name] = str(value).lower() in {"1", "true", "yes", "on", "checked"}
    return payload


def validation_error_payload(error):
    if hasattr(error, "message_dict"):
        return {
            "detail": "Please correct the highlighted fields.",
            "errors": error.message_dict,
        }
    messages = getattr(error, "messages", None) or [str(error)]
    return {
        "detail": " ".join(messages),
        "errors": {"__all__": messages},
    }


def date_value(value):
    if not value:
        return None
    if hasattr(value, "date"):
        value = value.date()
    return value.isoformat()


def datetime_value(value):
    if not value:
        return None
    return value.isoformat()


def subscription_payload(subscription):
    next_transaction_date = subscription.get_next_transaction_date()
    return {
        "id": subscription.id,
        "name": subscription.name,
        "description": subscription.description or "",
        "category": subscription.category,
        "amount": money(subscription.amount),
        "periodicity": subscription.periodicity,
        "startDate": date_value(subscription.start_date),
        "isActive": subscription.is_active,
        "renewedAt": datetime_value(subscription.renewed_at),
        "nextTransactionDate": date_value(next_transaction_date),
    }


def subscription_summary(user):
    subscription_totals = {
        row["periodicity"]: row["total"]
        for row in (
            Subscription.objects
            .filter(~Q(category="salary"), user=user, is_active=True)
            .values("periodicity")
            .annotate(total=coalesced_sum("amount"))
        )
    }
    daily_spend = subscription_totals.get("daily", ZERO) * 30
    weekly_spend = subscription_totals.get("weekly", ZERO) * 4
    monthly_spend = subscription_totals.get("monthly", ZERO)
    annual_spend = subscription_totals.get("annually", ZERO) / Decimal("12")
    weekly_spend += daily_spend
    monthly_spend += weekly_spend
    total_annual_spend = monthly_spend * 12 + annual_spend
    return {
        "dailySpend": money(daily_spend),
        "weeklySpend": money(weekly_spend),
        "monthlySpend": money(monthly_spend),
        "annualSpend": money(annual_spend),
        "totalAnnualSpend": money(total_annual_spend),
    }


def subscriptions_payload(user):
    language = getattr(user, "language", "en")
    return {
        "subscriptions": [
            subscription_payload(subscription)
            for subscription in Subscription.objects.filter(user=user, is_active=True)
        ],
        "summary": subscription_summary(user),
        "categoryChoices": category_choice_payload(language),
        "periodicityChoices": choice_payload(Subscription.PERIODICITY_CHOICES),
    }


def goal_payload(goal):
    raw_progress = float(goal.get_progress() or 0)
    progress_percent = min(max(raw_progress, 0), 100)
    remaining = (goal.target_amount or ZERO) - (goal.current_amount or ZERO)
    return {
        "id": goal.id,
        "name": goal.name,
        "category": goal.category,
        "description": goal.description or "",
        "targetAmount": money(goal.target_amount),
        "currentAmount": money(goal.current_amount),
        "targetDate": date_value(goal.target_date),
        "isCompleted": goal.is_completed,
        "progressPercent": progress_percent,
        "progressValue": round(raw_progress, 1),
        "remainingAmount": money(remaining if remaining > ZERO else ZERO),
        "createdAt": datetime_value(goal.created_at),
        "updatedAt": datetime_value(goal.updated_at),
    }


def goals_payload(user):
    goals = list(Goals.objects.filter(user=user))
    goal_rows = [goal_payload(goal) for goal in goals]
    total_goals = len(goal_rows)
    completed_goals = sum(1 for goal in goal_rows if goal["isCompleted"])
    active_goals = total_goals - completed_goals
    average_progress = round(
        sum(goal["progressPercent"] for goal in goal_rows) / total_goals,
        1,
    ) if total_goals else 0
    return {
        "goals": goal_rows,
        "summary": {
            "totalGoals": total_goals,
            "completedGoals": completed_goals,
            "activeGoals": active_goals,
            "averageProgress": average_progress,
            "totalTargetAmount": money(sum((goal.target_amount or ZERO for goal in goals), ZERO)),
            "totalCurrentAmount": money(sum((goal.current_amount or ZERO for goal in goals), ZERO)),
        },
        "categoryChoices": category_choice_payload(getattr(user, "language", "en")),
    }


def team_picture_url(team):
    picture = getattr(team, "team_picture", None)
    if picture:
        try:
            return picture.url
        except Exception:
            return str(picture)
    return getattr(team, "get_profile_picture", "") or ""


def simple_user_payload(user):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email or "",
        "firstName": user.first_name or "",
        "lastName": user.last_name or "",
        "profilePictureUrl": getattr(user, "profile_picture_url", "") or "",
    }


def team_payload(team, include_members=False):
    payload = {
        "id": team.id,
        "teamCode": team.team_code,
        "name": team.name,
        "description": team.description or "",
        "pictureUrl": team_picture_url(team),
        "creator": simple_user_payload(team.creator),
        "membersCount": team.users.count(),
        "detailUrl": reverse("tracker:team_details", args=[team.team_code]),
    }
    if include_members:
        payload["members"] = [
            simple_user_payload(member)
            for member in team.users.all().order_by("username")
        ]
    return payload


def transaction_payload(transaction):
    return {
        "id": transaction.transaction_hash,
        "transactionHash": transaction.transaction_hash,
        "description": transaction.description,
        "amount": money(transaction.amount),
        "category": transaction.category,
        "transactionType": transaction.transaction_type,
        "date": datetime_value(transaction.date),
        "teamId": transaction.team_id,
        "teamCode": transaction.team.team_code if transaction.team else "",
        "teamName": transaction.team.name if transaction.team else "",
        "editUrl": reverse("tracker:edit_transaction", args=[transaction.transaction_hash]),
        "deleteUrl": reverse("tracker:delete_transaction", args=[transaction.transaction_hash]),
    }


def transaction_options_payload(user):
    return {
        "categoryChoices": category_choice_payload(getattr(user, "language", "en")),
        "transactionTypeChoices": choice_payload(Transaction.TRANSACTION_TYPES),
        "teams": [
            team_payload(team)
            for team in Team.objects.filter(users=user).select_related("creator").order_by("name")
        ],
    }


def transaction_form_payload(request):
    payload = request.data.copy()
    if payload.get("team") in (None, "", "null", "undefined"):
        payload["team"] = ""
    return payload


def update_goals_for_amounts(category, amounts_by_user_id):
    goals = list(Goals.objects.filter(user_id__in=amounts_by_user_id.keys(), category=category))
    for goal in goals:
        goal.current_amount += amounts_by_user_id.get(goal.user_id, ZERO)
        if goal.current_amount >= goal.target_amount:
            goal.is_completed = True
    if goals:
        Goals.objects.bulk_update(goals, ["current_amount", "is_completed"])


def apply_personal_transaction_goal_progress(user, transaction):
    goals = list(Goals.objects.filter(user=user, category=transaction.category))
    for goal in goals:
        goal.current_amount += transaction.amount
        if goal.current_amount >= goal.target_amount:
            goal.is_completed = True
    if goals:
        Goals.objects.bulk_update(goals, ["current_amount", "is_completed"])


def contribution_payload(contribution):
    transaction = contribution.transaction
    return {
        "id": contribution.id,
        "transactionHash": transaction.transaction_hash,
        "description": transaction.description,
        "category": transaction.category,
        "amount": money(contribution.amount),
        "paid": contribution.paid,
        "excluded": contribution.excluded,
        "user": simple_user_payload(contribution.user),
        "transactionType": transaction.transaction_type,
        "teamName": transaction.team.name if transaction.team else "",
    }


def split_context_payload(request, transaction, posted=None):
    members = list(transaction.team.users.all().order_by("username"))
    members_count = len(members)
    amount_per_member = decimal_money(transaction.amount / members_count) if members_count else ZERO
    existing_payer = (
        Contribution.objects
        .filter(transaction=transaction, excluded=False, paid=True)
        .order_by("id")
        .first()
    )
    return {
        "transaction": transaction_payload(transaction),
        "members": [simple_user_payload(member) for member in members],
        "amountPerMember": money(amount_per_member),
        "splitModes": [
            {"code": "equal", "label": "Equal"},
            {"code": "exact", "label": "Exact amounts"},
            {"code": "percentage", "label": "Percentages"},
            {"code": "shares", "label": "Shares"},
        ],
        "defaultPayerId": (existing_payer.user_id if existing_payer else transaction.user_id) or request.user.id,
        "includePayerInSplit": True,
        "contributions": [
            contribution_payload(contribution)
            for contribution in Contribution.objects.filter(transaction=transaction, excluded=False).select_related("user")
        ],
        "submitted": posted or {},
    }


def split_post_value(data, name, default=""):
    value = data.get(name, default)
    if value is None:
        return default
    return str(value)


def split_post_bool(data, name, default=False):
    value = data.get(name, default)
    if isinstance(value, bool):
        return value
    return str(value).lower() in {"1", "true", "yes", "on", "checked"}


def save_split_contributions(request, transaction):
    members = list(transaction.team.users.all().order_by("username"))
    members_count = len(members)
    if members_count == 0:
        return False, {"detail": "This team has no members to split with."}

    data = request.data
    split_mode = normalize_split_mode(split_post_value(data, "split_mode", "equal"))
    selected_payer_id = split_post_value(data, "payer_id", str(transaction.user_id or request.user.id))
    include_payer_in_split = split_post_bool(data, "include_payer_in_split", True)
    payer = next((member for member in members if str(member.id) == selected_payer_id), None)
    if payer is None:
        return False, {"detail": "Please choose a valid payer from the team."}

    amounts_by_user_id = {}
    expected_total = decimal_money(transaction.amount)
    active_members = [
        member for member in members
        if include_payer_in_split or member.id != payer.id
    ]
    validation_error = None

    if not active_members:
        validation_error = "At least one team member must be included in the split."
    elif split_mode == "exact":
        has_invalid_amount = False
        for member in members:
            parsed_amount = parse_decimal_input(data.get(f"amount_{member.id}"))
            if member.id == payer.id and not include_payer_in_split:
                parsed_amount = ZERO
            if parsed_amount is None or parsed_amount < ZERO:
                has_invalid_amount = True
                continue
            amounts_by_user_id[member.id] = parsed_amount
        if has_invalid_amount or len(amounts_by_user_id) != members_count:
            validation_error = "Every member must have a valid non-negative amount."
    elif split_mode == "equal":
        allocated = allocate_weighted_amount(expected_total, [(member.id, Decimal("1")) for member in active_members])
        if allocated is None:
            validation_error = "Equal split needs at least one participant."
        else:
            for member in members:
                amounts_by_user_id[member.id] = allocated.get(member.id, ZERO)
    elif split_mode == "percentage":
        percentages_by_user_id = {}
        total_percentage = ZERO
        has_invalid_percentage = False
        for member in members:
            if member.id == payer.id and not include_payer_in_split:
                percentages_by_user_id[member.id] = ZERO
                continue
            parsed_percentage = parse_non_negative_number(data.get(f"percentage_{member.id}"))
            if parsed_percentage is None:
                has_invalid_percentage = True
                continue
            percentages_by_user_id[member.id] = parsed_percentage
            if member in active_members:
                total_percentage += parsed_percentage

        if has_invalid_percentage:
            validation_error = "Every member must have a valid percentage."
        elif decimal_money(total_percentage) != Decimal("100.00"):
            validation_error = "Percentages for included members must add up to 100."
        else:
            allocated = allocate_weighted_amount(
                expected_total,
                [(member.id, percentages_by_user_id.get(member.id, ZERO)) for member in active_members],
            )
            if allocated is None:
                validation_error = "At least one included member must have a percentage above 0."
            else:
                for member in members:
                    amounts_by_user_id[member.id] = allocated.get(member.id, ZERO)
    elif split_mode == "shares":
        shares_by_user_id = {}
        has_invalid_share = False
        for member in members:
            if member.id == payer.id and not include_payer_in_split:
                shares_by_user_id[member.id] = ZERO
                continue
            parsed_share = parse_non_negative_number(data.get(f"share_{member.id}"))
            if parsed_share is None:
                has_invalid_share = True
                continue
            shares_by_user_id[member.id] = parsed_share

        if has_invalid_share:
            validation_error = "Every member must have a valid share value."
        else:
            allocated = allocate_weighted_amount(
                expected_total,
                [(member.id, shares_by_user_id.get(member.id, ZERO)) for member in active_members],
            )
            if allocated is None:
                validation_error = "At least one included member must have a share above 0."
            else:
                for member in members:
                    amounts_by_user_id[member.id] = allocated.get(member.id, ZERO)
    else:
        validation_error = "Invalid split mode selected."

    posted_total = decimal_money(sum(amounts_by_user_id.values(), ZERO))
    if validation_error:
        return False, {"detail": validation_error}
    if len(amounts_by_user_id) != members_count:
        return False, {"detail": "Every member must have a contribution amount."}
    if not include_payer_in_split and amounts_by_user_id.get(payer.id, ZERO) != ZERO:
        return False, {"detail": "Payer share must be 0 when payer is excluded from split."}
    if posted_total != expected_total:
        return False, {"detail": f"Split total ({posted_total}) must match transaction amount ({expected_total})."}

    contribution_rows = [
        Contribution(
            transaction=transaction,
            user=member,
            amount=amounts_by_user_id.get(member.id, ZERO),
            paid=member.id == payer.id,
            excluded=False,
        )
        for member in members
    ]

    with db_transaction.atomic():
        Contribution.objects.filter(
            transaction=transaction,
            user_id__in=amounts_by_user_id.keys(),
            excluded=False,
        ).delete()
        Contribution.objects.bulk_create(contribution_rows)
        Contribution.objects.filter(transaction=transaction).exclude(user=payer).update(paid=False)
        update_goals_for_amounts(transaction.category, amounts_by_user_id)

        if model_table_exists(TeamExpenseAlert):
            notification_rows = []
            for member in members:
                if member.id == request.user.id:
                    continue
                notification_rows.append(
                    TeamExpenseAlert(
                        team=transaction.team,
                        transaction=transaction,
                        recipient=member,
                        actor=request.user,
                        message=(
                            f"{request.user.username} added {transaction.description} ({expected_total}), "
                            f"paid by {payer.username}"
                        )[:255],
                    )
                )
            try:
                if notification_rows:
                    TeamExpenseAlert.objects.bulk_create(notification_rows)
            except (ProgrammingError, OperationalError):
                pass

    return True, {
        "transaction": transaction_payload(transaction),
        "teamCode": transaction.team.team_code,
        "contributions": [
            contribution_payload(contribution)
            for contribution in Contribution.objects.filter(transaction=transaction, excluded=False).select_related("user")
        ],
    }


def relation_payload(entry):
    return {
        "member": simple_user_payload(entry["member"]),
        "youOwe": money(entry["you_owe"]),
        "owesYou": money(entry["owes_you"]),
    }


def settlement_plan_payload(entry):
    return {
        "fromUser": simple_user_payload(entry["from_user"]),
        "toUser": simple_user_payload(entry["to_user"]),
        "amount": money(entry["amount"]),
    }


def team_detail_payload(request, team, focus_target=""):
    members, balances, pair_debts = build_team_debt_snapshot(team)
    member_relations = build_member_relations_for_user(request.user, members, pair_debts)
    total_you_owe = sum((entry["you_owe"] for entry in member_relations), ZERO)
    total_owes_you = sum((entry["owes_you"] for entry in member_relations), ZERO)
    settlement_plan = build_settlement_plan(members, balances)

    settlement_store_ready = settlement_storage_ready()
    settlement_history_rows = []
    if settlement_store_ready:
        try:
            recent_settlements = (
                TeamSettlement.objects
                .filter(team=team)
                .select_related("from_user", "to_user", "confirmed_by")
                .order_by("-created_at")[:25]
            )
            settlement_history_rows = [
                {
                    "id": settlement.id,
                    "anchor": f"settlement-{settlement.id}",
                    "fromUser": simple_user_payload(settlement.from_user),
                    "toUser": simple_user_payload(settlement.to_user),
                    "amount": money(settlement.amount),
                    "createdAt": datetime_value(settlement.created_at),
                    "note": settlement.note,
                    "status": settlement.status,
                    "confirmedAt": datetime_value(settlement.confirmed_at),
                    "confirmedByUsername": settlement.confirmed_by.username if settlement.confirmed_by else "",
                    "canConfirm": (
                        settlement.status == TeamSettlement.STATUS_PENDING
                        and settlement.to_user_id == request.user.id
                    ),
                }
                for settlement in recent_settlements
            ]
        except (ProgrammingError, OperationalError):
            settlement_history_rows = []

    split_transactions = (
        Transaction.objects
        .filter(team=team, transaction_type="expense")
        .select_related("user")
        .prefetch_related(
            Prefetch(
                "contributions",
                queryset=Contribution.objects.filter(excluded=False).select_related("user").order_by("id"),
            )
        )
        .order_by("-date")[:25]
    )
    split_records = []
    for transaction in split_transactions:
        contributions = list(transaction.contributions.all())
        paid_marker = next((row for row in contributions if row.paid), None)
        payer_user = paid_marker.user if paid_marker else transaction.user
        description = str(transaction.description or "")
        if description.startswith("Settlement:"):
            continue

        lines = []
        for row in contributions:
            amount = decimal_money(row.amount or ZERO)
            if amount <= ZERO or row.user_id == payer_user.id:
                continue
            lines.append({
                "debtor": row.user.username,
                "creditor": payer_user.username,
                "amount": money(amount),
                "isPending": not row.paid,
            })

        split_records.append({
            "transaction": transaction_payload(transaction),
            "anchor": f"expense-{transaction.transaction_hash}",
            "payerUsername": payer_user.username,
            "totalAmount": money(transaction.amount),
            "lines": lines,
        })

    return {
        "team": team_payload(team, include_members=True),
        "memberRelations": [relation_payload(entry) for entry in member_relations],
        "totalYouOwe": money(total_you_owe),
        "totalOwesYou": money(total_owes_you),
        "myOutgoingSettlements": [
            settlement_plan_payload(row)
            for row in settlement_plan
            if row["from_user"].id == request.user.id
        ],
        "myIncomingSettlements": [
            settlement_plan_payload(row)
            for row in settlement_plan
            if row["to_user"].id == request.user.id
        ],
        "settlementHistory": settlement_history_rows,
        "settlementStoreReady": settlement_store_ready,
        "focusTarget": focus_target,
        "splitRecords": split_records,
    }


def notifications_payload(request, active_filter):
    allowed_filters = {"all", "unread", "expenses", "settlements"}
    if active_filter not in allowed_filters:
        active_filter = "all"

    feed_items = []
    unread_expense_count = 0
    pending_settlement_confirmations_count = 0

    expense_alerts = []
    if model_table_exists(TeamExpenseAlert):
        try:
            alerts_qs = (
                TeamExpenseAlert.objects
                .filter(recipient=request.user)
                .select_related("team", "actor", "transaction")
                .order_by("-created_at")
            )
            unread_expense_count = alerts_qs.filter(is_read=False).count()
            if active_filter == "unread":
                alerts_qs = alerts_qs.filter(is_read=False)
            expense_alerts = list(alerts_qs[:120])
        except (ProgrammingError, OperationalError):
            expense_alerts = []
            unread_expense_count = 0

    if active_filter in {"all", "unread", "expenses"}:
        for alert in expense_alerts:
            expense_anchor = f"expense-{alert.transaction.transaction_hash}"
            feed_items.append({
                "kind": "expense",
                "id": alert.id,
                "createdAt": datetime_value(alert.created_at),
                "isUnread": not alert.is_read,
                "teamName": alert.team.name,
                "teamCode": alert.team.team_code,
                "actorUsername": alert.actor.username,
                "transactionDescription": str(alert.transaction.description or ""),
                "amount": money(alert.transaction.amount),
                "deepLink": f"{reverse('tracker:team_details', args=[alert.team.team_code])}?focus={expense_anchor}#{expense_anchor}",
                "canMarkRead": not alert.is_read,
            })

    settlement_items = []
    if settlement_storage_ready():
        try:
            settlements_qs = (
                TeamSettlement.objects
                .filter(Q(from_user=request.user) | Q(to_user=request.user))
                .select_related("team", "from_user", "to_user", "confirmed_by")
                .order_by("-created_at")
            )
            pending_settlement_confirmations_count = settlements_qs.filter(
                to_user=request.user,
                status=TeamSettlement.STATUS_PENDING,
            ).count()
            if active_filter == "unread":
                settlements_qs = settlements_qs.filter(
                    to_user=request.user,
                    status=TeamSettlement.STATUS_PENDING,
                )
            settlement_items = list(settlements_qs[:120])
        except (ProgrammingError, OperationalError):
            settlement_items = []
            pending_settlement_confirmations_count = 0

    if active_filter in {"all", "unread", "settlements"}:
        for settlement in settlement_items:
            settlement_anchor = f"settlement-{settlement.id}"
            is_incoming = settlement.to_user_id == request.user.id
            is_pending = settlement.status == TeamSettlement.STATUS_PENDING
            feed_items.append({
                "kind": "settlement",
                "id": settlement.id,
                "createdAt": datetime_value(settlement.created_at),
                "isUnread": is_pending and is_incoming,
                "teamName": settlement.team.name,
                "teamCode": settlement.team.team_code,
                "fromUsername": settlement.from_user.username,
                "toUsername": settlement.to_user.username,
                "amount": money(settlement.amount),
                "deepLink": f"{reverse('tracker:team_details', args=[settlement.team.team_code])}?focus={settlement_anchor}#{settlement_anchor}",
                "canConfirm": is_pending and is_incoming,
                "status": settlement.status,
                "isPending": is_pending,
                "isIncoming": is_incoming,
            })

    feed_items.sort(key=lambda item: item["createdAt"] or "", reverse=True)
    paginator = Paginator(feed_items, 20)
    feed_page = paginator.get_page(request.query_params.get("page", 1))
    return {
        "activeFilter": active_filter,
        "items": list(feed_page.object_list),
        "unreadExpenseCount": unread_expense_count,
        "pendingSettlementConfirmationsCount": pending_settlement_confirmations_count,
        "unreadTotalCount": unread_expense_count + pending_settlement_confirmations_count,
        "page": {
            "number": feed_page.number,
            "numPages": paginator.num_pages,
            "hasNext": feed_page.has_next(),
            "hasPrevious": feed_page.has_previous(),
        },
    }


COMPANY_RESOURCE_CONFIG = {
    "bank-accounts": {
        "title": "Bank accounts",
        "singular": "Bank account",
        "model": CompanyBankAccount,
        "form": CompanyBankAccountForm,
        "permission": "can_manage_records",
        "search": ("label", "bank_name", "iban", "notes"),
        "amount": "current_balance",
    },
    "counterparties": {
        "title": "Counterparties",
        "singular": "Counterparty",
        "model": CompanyCounterparty,
        "form": CompanyCounterpartyForm,
        "permission": "can_manage_records",
        "search": ("name", "nif", "contact", "email", "address"),
    },
    "employees": {
        "title": "Employees",
        "singular": "Employee",
        "model": CompanyEmployee,
        "form": CompanyEmployeeForm,
        "permission": "can_manage_payroll",
        "search": ("name", "nif", "niss", "contract_type", "notes"),
        "amount": "default_gross_salary",
    },
    "documents": {
        "title": "Documents",
        "singular": "Document",
        "model": CompanyDocument,
        "form": CompanyDocumentForm,
        "permission": "can_manage_documents",
        "profile_form": True,
        "search": ("title", "category", "invoice_number", "extracted_supplier_nif", "notes"),
        "amount": "extracted_total",
    },
    "vehicles": {
        "title": "Vehicles",
        "singular": "Vehicle",
        "model": CompanyVehicle,
        "form": CompanyVehicleForm,
        "permission": "can_manage_records",
        "search": ("label", "plate", "ownership", "notes"),
    },
    "expense-rules": {
        "title": "Expense rules",
        "singular": "Expense rule",
        "model": CompanyExpenseCategoryRule,
        "form": CompanyExpenseCategoryRuleForm,
        "permission": "can_manage_records",
        "search": ("name", "reference_code", "default_cost_center", "notes"),
        "amount": "default_amount",
    },
    "records": {
        "title": "Records",
        "singular": "Record",
        "model": CompanyFinancialRecord,
        "form": CompanyFinancialRecordForm,
        "permission": "can_manage_records",
        "profile_form": True,
        "search": ("description", "category", "cost_center", "invoice_number", "notes"),
        "amount": "total_amount",
    },
    "obligations": {
        "title": "Tax obligations",
        "singular": "Tax obligation",
        "model": CompanyTaxObligation,
        "form": CompanyTaxObligationForm,
        "permission": "can_manage_records",
        "profile_form": True,
        "search": ("title", "obligation_type", "responsible", "notes"),
        "amount": "estimated_amount",
    },
    "members": {
        "title": "Company users",
        "singular": "Company user",
        "model": CompanyMembership,
        "form": CompanyMembershipForm,
        "permission": "can_manage_members",
        "profile_form": True,
        "search": ("access_role", "notes"),
    },
}


def serialized_value(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return money(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "pk"):
        return str(value.pk)
    return str(value)


def field_type(field):
    widget = field.widget
    if isinstance(widget, forms.CheckboxInput):
        return "checkbox"
    if isinstance(field, forms.ModelMultipleChoiceField):
        return "multiselect"
    if isinstance(widget, forms.Select):
        return "select"
    if isinstance(widget, forms.Textarea):
        return "textarea"
    if isinstance(widget, forms.DateInput):
        return "date"
    if isinstance(widget, forms.NumberInput) or isinstance(field, forms.DecimalField):
        return "number"
    if isinstance(widget, forms.FileInput):
        return "file"
    return "text"


def field_choices(field):
    if not getattr(field, "choices", None):
        return []
    choices = []
    for value, label in field.choices:
        if value == "":
            choices.append({"code": "", "label": str(label)})
        else:
            choices.append({"code": str(value), "label": str(label)})
    return choices


def form_schema(form):
    fields = []
    for name, field in form.fields.items():
        if isinstance(field.widget, forms.HiddenInput):
            continue
        value = form.initial.get(name, "")
        if form.instance and getattr(form.instance, "pk", None):
            raw_value = getattr(form.instance, name, value)
            if isinstance(field, forms.ModelMultipleChoiceField):
                value = [str(item.pk) for item in raw_value.all()]
            else:
                value = serialized_value(raw_value)
        fields.append({
            "name": name,
            "label": str(field.label or name.replace("_", " ").title()),
            "type": field_type(field),
            "required": field.required,
            "value": value,
            "choices": field_choices(field),
            "helpText": str(field.help_text or ""),
        })
    return fields


def company_profile_payload(profile, request):
    access = company_access_context(request.user, profile) if profile else {}
    return {
        "id": profile.id,
        "displayName": profile.display_name,
        "nipc": profile.nipc or "",
        "vatPeriodicity": profile.vat_periodicity,
        "monthlyDocumentStatus": profile.monthly_document_status,
        "access": {
            "canManageMembers": bool(access.get("can_manage_members")),
            "canManageProfile": bool(access.get("can_manage_profile")),
            "canManageRecords": bool(access.get("can_manage_records")),
            "canManageDocuments": bool(access.get("can_manage_documents")),
            "canManagePayroll": bool(access.get("can_manage_payroll")),
            "canViewReports": bool(access.get("can_view_reports")),
            "isOwner": bool(access.get("is_owner")),
        },
    }


def company_resource_config(resource):
    return COMPANY_RESOURCE_CONFIG.get(resource)


def company_resource_queryset(profile, config):
    model = config["model"]
    if model is CompanyMembership:
        return profile.memberships.select_related("user", "employee")
    return model.objects.filter(profile=profile)


def company_item_title(item):
    for attr in ("display_name", "title", "label", "name", "description"):
        value = getattr(item, attr, None)
        if value:
            return str(value)
    if isinstance(item, CompanyMembership):
        return item.user.username
    return str(item)


def company_item_payload(item, config):
    amount_attr = config.get("amount")
    return {
        "id": item.pk,
        "title": company_item_title(item),
        "subtitle": item.__class__.__name__.replace("Company", ""),
        "amount": money(getattr(item, amount_attr)) if amount_attr and getattr(item, amount_attr, None) is not None else "",
        "createdAt": datetime_value(getattr(item, "created_at", None)),
        "updatedAt": datetime_value(getattr(item, "updated_at", None)),
        "isActive": bool(getattr(item, "is_active", True)),
    }


def company_form_for_config(config, profile, data=None, instance=None):
    kwargs = {}
    if config.get("profile_form"):
        kwargs["profile"] = profile
    return config["form"](data, instance=instance, **kwargs) if data is not None else config["form"](instance=instance, **kwargs)


def company_form_data(request, form):
    data = request.data.copy()
    for name, field in form.fields.items():
        if isinstance(field.widget, forms.CheckboxInput) and name not in data:
            data[name] = False
    return data


def save_company_form(config, profile, request, instance=None):
    empty_form = company_form_for_config(config, profile, instance=instance)
    form = company_form_for_config(config, profile, data=company_form_data(request, empty_form), instance=instance)
    if not form.is_valid():
        return None, form
    item = form.save(commit=False)
    if hasattr(item, "profile_id") and not item.profile_id:
        item.profile = profile
    if isinstance(item, CompanyMembership) and not item.pk:
        item.added_by = request.user
    if isinstance(item, CompanyFinancialRecord) and not item.pk:
        item.created_by = request.user
    item.save()
    if hasattr(form, "save_m2m"):
        form.save_m2m()
    if isinstance(item, CompanyMembership):
        form.ensure_employee_link(item)
    return item, form


def user_can_access_company_resource(request, profile, config):
    access = company_access_context(request.user, profile)
    permission = config.get("permission")
    if not permission:
        return True
    return bool(access.get("is_owner") or access.get(permission))


@extend_schema(examples=[HEALTH_EXAMPLE])
@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def health(request):
    return Response({
        "status": "ok",
        "service": "xpense-django",
        "authenticated": bool(request.user and request.user.is_authenticated),
    })


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
@ensure_csrf_cookie
def csrf_token(request):
    return Response({"csrfToken": get_token(request)})


class BootstrapView(APIView):
    @extend_schema(responses=BootstrapSerializer)
    def get(self, request):
        language, translations = translations_for_language(getattr(request.user, "language", "en"))
        payload = {
            "user": user_payload(request.user),
            "notifications": notification_summary(request.user),
            "companyAccess": company_access(request.user),
            "translations": translations,
        }
        payload["user"]["language"] = language
        return Response(payload)


class TranslationsView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        language = request.query_params.get("language")
        if not language and request.user.is_authenticated:
            language = getattr(request.user, "language", "en")
        language, translations = translations_for_language(language or "en")
        return Response({
            "language": language,
            "translations": translations,
            "categoryChoices": category_choices_for_language(language),
        })


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        username = (request.data.get("username") or "").strip()
        password = request.data.get("password") or ""
        user = authenticate(request, username=username, password=password)
        if user is None:
            return Response(
                {"detail": "Invalid username or password."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        login(request, user)
        return Response({"user": user_payload(user)})


@method_decorator(csrf_protect, name="dispatch")
class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        form = CustomUserCreationForm(request.data)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        user = form.save()
        selected_picture = request.data.get("selected_profile_picture")
        if selected_picture:
            user.profile_picture = selected_picture
            user.save(update_fields=["profile_picture"])
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return Response({"user": user_payload(user)}, status=status.HTTP_201_CREATED)


class CurrentUserView(APIView):
    def get(self, request):
        return Response({"user": user_payload(request.user)})


def parse_dashboard_date(raw_value, default_value):
    try:
        return datetime.strptime(raw_value, "%Y-%m-%d")
    except (TypeError, ValueError):
        return default_value


def dashboard_balance(transactions, contributions):
    transaction_total = sum(
        (transaction.amount if transaction.transaction_type == "add" else -transaction.amount)
        for transaction in transactions
    )
    contribution_total = sum(
        (
            contribution.amount
            if contribution.transaction.transaction_type == "add"
            else -contribution.amount
        )
        for contribution in contributions
    )
    return transaction_total + contribution_total


def transaction_row(item):
    if isinstance(item, Transaction):
        signed_amount = item.amount if item.transaction_type == "add" else -item.amount
        return {
            "id": item.transaction_hash,
            "kind": "transaction",
            "description": item.description,
            "category": item.category,
            "amount": money(item.amount),
            "signedAmount": money(signed_amount),
            "transactionType": item.transaction_type,
            "date": item.date.date().isoformat(),
            "teamName": item.team.name if item.team else "",
            "editUrl": reverse("tracker:edit_transaction", args=[item.transaction_hash]),
            "deleteUrl": reverse("tracker:delete_transaction", args=[item.transaction_hash]),
        }

    transaction = item.transaction
    signed_amount = item.amount if transaction.transaction_type == "add" else -item.amount
    return {
        "id": str(item.id),
        "kind": "contribution",
        "description": transaction.description,
        "category": transaction.category,
        "amount": money(item.amount),
        "signedAmount": money(signed_amount),
        "transactionType": transaction.transaction_type,
        "date": transaction.date.date().isoformat(),
        "teamName": transaction.team.name if transaction.team else "",
        "editUrl": None,
        "deleteUrl": reverse("tracker:exclude_contribution", args=[item.id]),
    }


class PersonalDashboardView(APIView):
    @extend_schema(responses=PersonalDashboardSerializer)
    def get(self, request):
        today = now()
        default_start_date = today.replace(day=1)
        default_end_date = today
        start_date_str = request.query_params.get("start", default_start_date.strftime("%Y-%m-%d"))
        end_date_str = request.query_params.get("end", default_end_date.strftime("%Y-%m-%d"))
        start_date = parse_dashboard_date(start_date_str, default_start_date)
        end_date = parse_dashboard_date(end_date_str, default_end_date) + timedelta(days=1) - timedelta(seconds=1)

        transactions = list(
            Transaction.objects
            .filter(user=request.user, team__isnull=True, date__range=[start_date, end_date])
            .select_related("team")
            .order_by("-date")[:50]
        )
        contributions = list(
            Contribution.objects
            .filter(user=request.user, excluded=False, transaction__date__range=[start_date, end_date])
            .select_related("transaction", "transaction__team")
            .order_by("-transaction__date")[:50]
        )
        combined = sorted(
            transactions + contributions,
            key=lambda item: item.date if isinstance(item, Transaction) else item.transaction.date,
            reverse=True,
        )

        subscriptions = Subscription.objects.filter(user=request.user, is_active=True)
        subscription_warnings = []
        for subscription in subscriptions:
            next_due_date = subscription.get_next_transaction_date()
            if next_due_date and make_aware(datetime.combine(next_due_date, datetime.min.time())) <= today:
                subscription_warnings.append({
                    "id": subscription.id,
                    "name": subscription.name,
                    "amount": money(subscription.amount),
                    "nextDate": next_due_date.isoformat(),
                })

        return Response({
            "currentBalance": money(dashboard_balance(transactions, contributions)),
            "startDate": start_date_str,
            "endDate": end_date_str,
            "transactions": [transaction_row(item) for item in combined[:10]],
            "subscriptionWarnings": subscription_warnings,
        })


class SubscriptionsView(APIView):
    @extend_schema(responses=SubscriptionsPayloadSerializer)
    def get(self, request):
        return Response(subscriptions_payload(request.user))

    def post(self, request):
        form = SubscriptionForm(raw_form_payload(request), user=request.user)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        subscription = form.save(commit=False)
        subscription.user = request.user
        subscription.save()
        return Response(subscription_payload(subscription), status=status.HTTP_201_CREATED)


class SubscriptionDetailView(APIView):
    def get_object(self, request, pk):
        return get_object_or_404(Subscription, pk=pk, user=request.user)

    def get(self, request, pk):
        return Response({
            "subscription": subscription_payload(self.get_object(request, pk)),
            "categoryChoices": category_choice_payload(getattr(request.user, "language", "en")),
            "periodicityChoices": choice_payload(Subscription.PERIODICITY_CHOICES),
        })

    def patch(self, request, pk):
        subscription = self.get_object(request, pk)
        data = raw_form_payload(request)
        form = SubscriptionForm(data, instance=subscription, user=request.user)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        form.save()
        return Response(subscription_payload(subscription))

    def delete(self, request, pk):
        subscription = self.get_object(request, pk)
        subscription.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SubscriptionRenewView(APIView):
    def post(self, request, pk):
        subscription = get_object_or_404(Subscription, pk=pk, user=request.user)
        subscription.renew()
        transaction_date = subscription.get_next_transaction_date()
        Transaction.objects.create(
            user=subscription.user,
            category=subscription.category,
            amount=subscription.amount,
            description=subscription.name,
            transaction_type="add" if subscription.category == "salary" else "expense",
            date=transaction_date,
        )
        return Response(subscription_payload(subscription))


class SubscriptionCancelView(APIView):
    def post(self, request, pk):
        subscription = get_object_or_404(Subscription, pk=pk, user=request.user)
        subscription.cancel()
        return Response(subscription_payload(subscription))


class GoalsView(APIView):
    @extend_schema(responses=GoalsPayloadSerializer)
    def get(self, request):
        return Response(goals_payload(request.user))

    def post(self, request):
        form = GoalForm(raw_form_payload(request), user=request.user)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        goal = form.save(commit=False)
        goal.user = request.user
        try:
            goal.save()
        except ValidationError as error:
            return Response(validation_error_payload(error), status=status.HTTP_400_BAD_REQUEST)
        return Response(goal_payload(goal), status=status.HTTP_201_CREATED)


class GoalDetailView(APIView):
    def get_object(self, request, pk):
        return get_object_or_404(Goals, pk=pk, user=request.user)

    def get(self, request, pk):
        return Response({
            "goal": goal_payload(self.get_object(request, pk)),
            "categoryChoices": category_choice_payload(getattr(request.user, "language", "en")),
        })

    def patch(self, request, pk):
        goal = self.get_object(request, pk)
        form = GoalForm(raw_form_payload(request), instance=goal, user=request.user)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        try:
            form.save()
        except ValidationError as error:
            return Response(validation_error_payload(error), status=status.HTTP_400_BAD_REQUEST)
        return Response(goal_payload(goal))

    def delete(self, request, pk):
        goal = self.get_object(request, pk)
        goal.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response({"detail": "Signed out."})


class ProfileView(APIView):
    def get(self, request):
        return Response({
            "user": user_payload(request.user),
            "profilePictureChoices": get_profile_pictures(),
            "languageChoices": choice_payload(request.user.LANGUAGES),
        })

    def patch(self, request):
        payload = {
            "username": request.data.get("username", request.user.username),
            "email": request.data.get("email", request.user.email),
            "language": request.data.get("language", getattr(request.user, "language", "en")),
            "profile_picture": request.data.get("profile_picture", getattr(request.user, "profile_picture", "")),
        }
        form = EditProfileForm(payload, instance=request.user)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        user = form.save(commit=False)
        selected_picture = request.data.get("selected_profile_picture") or request.data.get("profilePictureUrl")
        if selected_picture:
            user.profile_picture = selected_picture
        user.save()
        return Response({"user": user_payload(user)})


class ChangePasswordView(APIView):
    def post(self, request):
        form = ChangePasswordForm(request.data, user=request.user)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        request.user.set_password(form.cleaned_data["new_password"])
        request.user.save()
        update_session_auth_hash(request, request.user)
        return Response({"detail": "Password updated."})


class DeleteProfileView(APIView):
    def delete(self, request):
        request.user.delete()
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TransactionOptionsView(APIView):
    def get(self, request):
        return Response(transaction_options_payload(request.user))


class TransactionsView(APIView):
    def post(self, request):
        form = TransactionForm(transaction_form_payload(request), user=request.user)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        with db_transaction.atomic():
            transaction = form.save(commit=False)
            transaction.user = request.user
            if transaction.team and not transaction.team.users.filter(id=request.user.id).exists():
                return Response({"detail": "You are not a member of that team."}, status=status.HTTP_403_FORBIDDEN)
            transaction.save()
            if not transaction.team:
                apply_personal_transaction_goal_progress(request.user, transaction)
        return Response(
            {
                "transaction": transaction_payload(transaction),
                "needsContribution": bool(transaction.team_id),
                "nextUrl": (
                    reverse("tracker:add_contribution", args=[transaction.transaction_hash])
                    if transaction.team_id
                    else reverse("tracker:dashboard")
                ),
            },
            status=status.HTTP_201_CREATED,
        )


class TransactionDetailView(APIView):
    def get_object(self, request, transaction_hash):
        return get_object_or_404(
            Transaction.objects.select_related("team"),
            transaction_hash=transaction_hash,
            user=request.user,
        )

    def get(self, request, transaction_hash):
        return Response({
            "transaction": transaction_payload(self.get_object(request, transaction_hash)),
            **transaction_options_payload(request.user),
        })

    def patch(self, request, transaction_hash):
        transaction = self.get_object(request, transaction_hash)
        form = TransactionForm(transaction_form_payload(request), instance=transaction, user=request.user)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        updated = form.save(commit=False)
        if updated.team and not updated.team.users.filter(id=request.user.id).exists():
            return Response({"detail": "You are not a member of that team."}, status=status.HTTP_403_FORBIDDEN)
        updated.save()
        return Response({
            "transaction": transaction_payload(updated),
            "needsContribution": bool(updated.team_id),
            "nextUrl": (
                reverse("tracker:add_contribution", args=[updated.transaction_hash])
                if updated.team_id
                else reverse("tracker:dashboard")
            ),
        })

    def delete(self, request, transaction_hash):
        transaction = self.get_object(request, transaction_hash)
        try:
            transaction.delete()
        except (ProgrammingError, OperationalError):
            contribution_qs = Contribution.objects.filter(transaction_id=transaction.id)
            contribution_qs._raw_delete(using=contribution_qs.db)
            if model_table_exists(TeamExpenseAlert):
                alert_qs = TeamExpenseAlert.objects.filter(transaction_id=transaction.id)
                alert_qs._raw_delete(using=alert_qs.db)
            transaction_qs = Transaction.objects.filter(pk=transaction.pk)
            transaction_qs._raw_delete(using=transaction_qs.db)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TransactionContributionsView(APIView):
    def get_transaction(self, request, transaction_hash):
        return get_object_or_404(
            Transaction.objects.select_related("team", "user"),
            transaction_hash=transaction_hash,
            user=request.user,
            team__isnull=False,
        )

    def get(self, request, transaction_hash):
        transaction = self.get_transaction(request, transaction_hash)
        return Response(split_context_payload(request, transaction))

    def post(self, request, transaction_hash):
        transaction = self.get_transaction(request, transaction_hash)
        ok, payload = save_split_contributions(request, transaction)
        if not ok:
            return Response(payload, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload)


class ContributionExcludeView(APIView):
    def get(self, request, pk):
        contribution = get_object_or_404(
            Contribution.objects.select_related("transaction", "transaction__team", "user"),
            pk=pk,
            user=request.user,
        )
        return Response({"contribution": contribution_payload(contribution)})

    def post(self, request, pk):
        contribution = get_object_or_404(Contribution, pk=pk, user=request.user)
        contribution.exclude()
        return Response(contribution_payload(contribution))


class TeamMembersView(APIView):
    def get(self, request, pk):
        team = get_object_or_404(Team.objects.filter(users=request.user), pk=pk)
        return Response({
            "members": [simple_user_payload(member) for member in team.users.all().order_by("username")]
        })


class BalanceDataView(APIView):
    def get(self, request):
        today = now()
        thirty_days_ago = today - timedelta(days=30)

        transactions_by_day = (
            Transaction.objects
            .filter(user=request.user, team__isnull=True, date__gte=thirty_days_ago)
            .annotate(day=TruncDate("date"))
            .values("day", "transaction_type")
            .annotate(total=coalesced_sum("amount"))
        )
        contributions_by_day = (
            Contribution.objects
            .filter(user=request.user, transaction__date__gte=thirty_days_ago, excluded=False)
            .annotate(day=TruncDate("transaction__date"))
            .values("day", "transaction__transaction_type")
            .annotate(total=coalesced_sum("amount"))
        )

        daily_totals = {}
        for row in transactions_by_day:
            daily_totals.setdefault(row["day"], ZERO)
            daily_totals[row["day"]] += row["total"] if row["transaction_type"] == "add" else -row["total"]
        for row in contributions_by_day:
            daily_totals.setdefault(row["day"], ZERO)
            daily_totals[row["day"]] += row["total"] if row["transaction__transaction_type"] == "add" else -row["total"]

        current_balance = ZERO
        rows = []
        for i in range(31):
            day = thirty_days_ago + timedelta(days=i)
            day_key = day.date()
            current_balance += daily_totals.get(day_key, ZERO)
            rows.append({"date": day.strftime("%Y-%m-%d"), "balance": money(current_balance)})
        return Response(rows)


class GraphDataView(APIView):
    def get(self, request):
        start_date = request.query_params.get("start_date")
        end_date = request.query_params.get("end_date")
        if start_date and end_date:
            start_date = datetime.strptime(start_date, "%Y-%m-%d")
            end_date = datetime.strptime(end_date, "%Y-%m-%d")
        else:
            end_date = now()
            start_date = end_date - timedelta(days=7)

        try:
            selected_team_ids = [int(team_id) for team_id in request.query_params.getlist("team_ids")]
        except ValueError:
            return Response({"detail": "Invalid team id."}, status=status.HTTP_400_BAD_REQUEST)

        teams = list(Team.objects.filter(users=request.user, id__in=selected_team_ids).only("id", "name"))
        team_totals = {team.id: ZERO for team in teams}
        transaction_rows = (
            Transaction.objects
            .filter(user=request.user, team__id__in=team_totals.keys(), date__range=[start_date, end_date])
            .values("team_id", "transaction_type")
            .annotate(total=coalesced_sum("amount"))
        )
        contribution_rows = (
            Contribution.objects
            .filter(
                user=request.user,
                excluded=False,
                transaction__date__range=[start_date, end_date],
                transaction__team__id__in=team_totals.keys(),
            )
            .values("transaction__team_id", "transaction__transaction_type")
            .annotate(total=coalesced_sum("amount"))
        )
        for row in transaction_rows:
            team_totals[row["team_id"]] += row["total"] if row["transaction_type"] == "add" else -row["total"]
        for row in contribution_rows:
            team_id = row["transaction__team_id"]
            team_totals[team_id] += row["total"] if row["transaction__transaction_type"] == "add" else -row["total"]
        return Response({
            "totalSpentPerTeam": [
                {"team": team.name, "totalSpent": money(team_totals[team.id])}
                for team in teams
            ]
        })


class IntegratedPositionView(APIView):
    def get(self, request):
        current_year = datetime.now().year
        transaction_totals = {
            row["transaction_type"]: row["total"]
            for row in (
                Transaction.objects
                .filter(user=request.user, team__isnull=True, date__year=current_year)
                .values("transaction_type")
                .annotate(total=coalesced_sum("amount"))
            )
        }
        contribution_totals = {
            row["transaction__transaction_type"]: row["total"]
            for row in (
                Contribution.objects
                .filter(user=request.user, transaction__date__year=current_year, excluded=False)
                .values("transaction__transaction_type")
                .annotate(total=coalesced_sum("amount"))
            )
        }
        total_income = transaction_totals.get("add", ZERO) + contribution_totals.get("add", ZERO)
        total_expense = transaction_totals.get("expense", ZERO) + contribution_totals.get("expense", ZERO)
        profit = total_income - total_expense
        profit_ratio = float((profit / total_income) * 100) if total_income > 0 else 0
        return Response({
            "year": current_year,
            "totalIncome": money(total_income),
            "totalExpense": money(total_expense),
            "profit": money(profit),
            "profitRatio": round(profit_ratio, 1),
        })


class MonthlyReportView(APIView):
    def get(self, request):
        current_year = datetime.now().year
        monthly_balance = {month: {"income": ZERO, "expense": ZERO} for month in range(1, 13)}
        transaction_rows = (
            Transaction.objects
            .filter(user=request.user, team__isnull=True, date__year=current_year)
            .annotate(month=ExtractMonth("date"))
            .values("month", "transaction_type")
            .annotate(total=coalesced_sum("amount"))
        )
        contribution_rows = (
            Contribution.objects
            .filter(user=request.user, transaction__date__year=current_year, excluded=False)
            .annotate(month=ExtractMonth("transaction__date"))
            .values("month", "transaction__transaction_type")
            .annotate(total=coalesced_sum("amount"))
        )
        for row in transaction_rows:
            bucket = "income" if row["transaction_type"] == "add" else "expense"
            monthly_balance[row["month"]][bucket] += row["total"]
        for row in contribution_rows:
            bucket = "income" if row["transaction__transaction_type"] == "add" else "expense"
            monthly_balance[row["month"]][bucket] += row["total"]
        return Response([
            {
                "month": datetime(current_year, month, 1).strftime("%b"),
                "income": money(monthly_balance[month]["income"]),
                "expense": money(monthly_balance[month]["expense"]),
            }
            for month in range(1, 13)
        ])


class CategoryReportView(APIView):
    def get(self, request):
        current_year = datetime.now().year
        category_expenses = {}
        transaction_rows = (
            Transaction.objects
            .filter(user=request.user, team__isnull=True, date__year=current_year, transaction_type="expense")
            .values("category")
            .annotate(total=coalesced_sum("amount"))
        )
        contribution_rows = (
            Contribution.objects
            .filter(
                user=request.user,
                transaction__date__year=current_year,
                transaction__transaction_type="expense",
                excluded=False,
            )
            .values("transaction__category")
            .annotate(total=coalesced_sum("amount"))
        )
        for row in transaction_rows:
            category_expenses.setdefault(row["category"], ZERO)
            category_expenses[row["category"]] += row["total"]
        for row in contribution_rows:
            category_expenses.setdefault(row["transaction__category"], ZERO)
            category_expenses[row["transaction__category"]] += row["total"]
        return Response([
            {"category": category, "expense": money(amount)}
            for category, amount in category_expenses.items()
        ])


class TeamsView(APIView):
    def get(self, request):
        teams = request.user.teams.select_related("creator").prefetch_related("users").order_by("name")
        return Response({
            "teams": [team_payload(team, include_members=True) for team in teams],
            "teamPictureChoices": get_profile_pictures(),
        })

    def post(self, request):
        form = TeamCreateForm(request.data)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        team = form.save(commit=False)
        selected_picture = request.data.get("selected_team_picture") or request.data.get("pictureUrl")
        if selected_picture:
            team.team_picture = selected_picture
        team.creator = request.user
        team.save()
        team.users.add(request.user)
        return Response(team_payload(team, include_members=True), status=status.HTTP_201_CREATED)


class TeamJoinView(APIView):
    def post(self, request):
        form = JoinTeamForm(request.data)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        team_code = form.cleaned_data["team_code"]
        team = Team.objects.filter(team_code=team_code).first()
        if team is None:
            return Response({"detail": "Invalid team number."}, status=status.HTTP_404_NOT_FOUND)
        team.users.add(request.user)
        return Response(team_payload(team, include_members=True))


class TeamDetailEditView(APIView):
    def get_object(self, request, team_code):
        return get_object_or_404(Team.objects.select_related("creator").prefetch_related("users"), team_code=team_code, users=request.user)

    def get(self, request, team_code):
        return Response({
            "team": team_payload(self.get_object(request, team_code), include_members=True),
            "teamPictureChoices": get_profile_pictures(),
        })

    def patch(self, request, team_code):
        team = self.get_object(request, team_code)
        if request.user != team.creator:
            return Response({"detail": "You are not authorized to edit this team."}, status=status.HTTP_403_FORBIDDEN)
        payload = {
            "name": request.data.get("name", team.name),
            "description": request.data.get("description", team.description),
            "team_picture": request.data.get("team_picture", getattr(team, "team_picture", "")),
        }
        form = TeamCreateForm(payload, instance=team)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        team = form.save(commit=False)
        selected_picture = request.data.get("selected_team_picture") or request.data.get("pictureUrl")
        if selected_picture:
            team.team_picture = selected_picture
        team.save()
        return Response(team_payload(team, include_members=True))

    def delete(self, request, team_code):
        team = self.get_object(request, team_code)
        if request.user != team.creator:
            return Response({"detail": "You are not authorized to delete this team."}, status=status.HTTP_403_FORBIDDEN)
        team.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TeamRemoveMemberView(APIView):
    def post(self, request, team_code, pk):
        team = get_object_or_404(Team.objects.prefetch_related("users"), team_code=team_code, users=request.user)
        user_to_remove = get_object_or_404(team.users, pk=pk)
        if request.user != team.creator and user_to_remove != request.user:
            return Response({"detail": "You are not authorized to remove this user."}, status=status.HTTP_403_FORBIDDEN)
        team.users.remove(user_to_remove)
        return Response(team_payload(team, include_members=True))


class TeamDetailsView(APIView):
    def get(self, request, team_code):
        team = get_object_or_404(Team.objects.prefetch_related("users"), team_code=team_code)
        if not team.users.filter(id=request.user.id).exists():
            return Response({"detail": "You are not allowed to view this team's details."}, status=status.HTTP_403_FORBIDDEN)
        if model_table_exists(TeamExpenseAlert):
            try:
                TeamExpenseAlert.objects.filter(team=team, recipient=request.user, is_read=False).update(is_read=True)
            except (ProgrammingError, OperationalError):
                pass
        return Response(team_detail_payload(request, team, (request.query_params.get("focus") or "").strip()))


class TeamSettlementView(APIView):
    def post(self, request, team_code):
        team = get_object_or_404(Team.objects.prefetch_related("users"), team_code=team_code)
        if not team.users.filter(id=request.user.id).exists():
            return Response({"detail": "You are not allowed to settle balances in this team."}, status=status.HTTP_403_FORBIDDEN)

        to_user = team.users.filter(id=request.data.get("to_user")).first()
        amount = parse_decimal_input(request.data.get("amount"))
        note = (request.data.get("note") or "").strip()
        if to_user is None:
            return Response({"detail": "Please choose a valid teammate."}, status=status.HTTP_400_BAD_REQUEST)
        if to_user.id == request.user.id:
            return Response({"detail": "You cannot settle with yourself."}, status=status.HTTP_400_BAD_REQUEST)
        if amount is None or amount <= ZERO:
            return Response({"detail": "Please enter a valid settlement amount."}, status=status.HTTP_400_BAD_REQUEST)

        _, _, pair_debts = build_team_debt_snapshot(team)
        outstanding = decimal_money(pair_debts[(request.user.id, to_user.id)] - pair_debts[(to_user.id, request.user.id)])
        if outstanding <= ZERO:
            return Response({"detail": f"You do not currently owe {to_user.username}."}, status=status.HTTP_400_BAD_REQUEST)

        max_payable = outstanding
        settlement_store_ready = settlement_storage_ready()
        if settlement_store_ready:
            try:
                pending_outgoing_total = (
                    TeamSettlement.objects
                    .filter(team=team, from_user=request.user, to_user=to_user, status=TeamSettlement.STATUS_PENDING)
                    .aggregate(total=coalesced_sum("amount"))["total"]
                )
                max_payable = decimal_money(outstanding - (pending_outgoing_total or ZERO))
            except (ProgrammingError, OperationalError):
                max_payable = outstanding
        if max_payable <= ZERO:
            return Response({"detail": f"You already have pending settlements to {to_user.username}."}, status=status.HTTP_400_BAD_REQUEST)
        if amount > max_payable:
            return Response({"detail": f"Maximum payable amount to {to_user.username} is {max_payable}."}, status=status.HTTP_400_BAD_REQUEST)

        with db_transaction.atomic():
            if settlement_store_ready:
                TeamSettlement.objects.create(
                    team=team,
                    from_user=request.user,
                    to_user=to_user,
                    amount=amount,
                    note=note[:255],
                    status=TeamSettlement.STATUS_PENDING,
                    confirmed_at=None,
                    confirmed_by=None,
                )
            else:
                description = f"Settlement: {request.user.username} -> {to_user.username}"
                if note:
                    description = f"{description} ({note[:80]})"
                settlement_tx = Transaction.objects.create(
                    user=request.user,
                    description=description[:255],
                    amount=amount,
                    category="other",
                    transaction_type="expense",
                    team=team,
                )
                Contribution.objects.create(transaction=settlement_tx, user=request.user, amount=ZERO, paid=True, excluded=False)
                Contribution.objects.create(transaction=settlement_tx, user=to_user, amount=amount, paid=False, excluded=False)
        return Response(team_detail_payload(request, team))


class TeamSettlementConfirmView(APIView):
    def post(self, request, team_code, settlement_id):
        team = get_object_or_404(Team.objects.prefetch_related("users"), team_code=team_code)
        if not team.users.filter(id=request.user.id).exists():
            return Response({"detail": "You are not allowed to confirm settlements in this team."}, status=status.HTTP_403_FORBIDDEN)
        if not settlement_storage_ready():
            return Response({"detail": "Settlement storage is not ready yet."}, status=status.HTTP_400_BAD_REQUEST)
        settlement = get_object_or_404(
            TeamSettlement.objects.select_related("from_user", "to_user"),
            pk=settlement_id,
            team=team,
        )
        if settlement.to_user_id != request.user.id:
            return Response({"detail": "Only the receiving member can confirm settlement receipt."}, status=status.HTTP_403_FORBIDDEN)
        if settlement.status != TeamSettlement.STATUS_CONFIRMED:
            settlement.status = TeamSettlement.STATUS_CONFIRMED
            settlement.confirmed_at = now()
            settlement.confirmed_by = request.user
            settlement.save(update_fields=["status", "confirmed_at", "confirmed_by"])
        return Response(team_detail_payload(request, team, f"settlement-{settlement.id}"))


class NotificationsView(APIView):
    def get(self, request):
        return Response(notifications_payload(request, (request.query_params.get("filter") or "all").strip().lower()))

    def post(self, request):
        action = (request.data.get("action") or "").strip()
        if action == "mark_read" and model_table_exists(TeamExpenseAlert):
            try:
                TeamExpenseAlert.objects.filter(
                    id=request.data.get("alert_id"),
                    recipient=request.user,
                    is_read=False,
                ).update(is_read=True)
            except (ProgrammingError, OperationalError):
                pass
        elif action == "mark_all_read" and model_table_exists(TeamExpenseAlert):
            try:
                TeamExpenseAlert.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
            except (ProgrammingError, OperationalError):
                pass
        return Response(notifications_payload(request, (request.data.get("filter") or "all").strip().lower()))


class CompanyOverviewView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request)
        if profile is None:
            return Response({
                "profile": None,
                "needsSetup": True,
                "resources": [],
            })

        fiscal_settings = get_company_fiscal_settings(profile)
        today = now().date()
        bank_balance = profile.bank_accounts.aggregate(total=coalesced_sum("current_balance"))["total"]
        receivable_total = (
            profile.financial_records
            .filter(record_type="income")
            .exclude(payment_status__in=["paid", "cancelled"])
            .aggregate(total=coalesced_sum("total_amount"))["total"]
        )
        payable_total = (
            profile.financial_records
            .filter(record_type__in=["expense", "payroll", "tax"])
            .exclude(payment_status__in=["paid", "cancelled"])
            .aggregate(total=coalesced_sum("total_amount"))["total"]
        )
        overdue_records = (
            profile.financial_records
            .filter(due_date__lt=today)
            .exclude(payment_status__in=["paid", "cancelled"])
            .count()
        )
        return Response({
            "profile": company_profile_payload(profile, request),
            "needsSetup": False,
            "stats": [
                {"label": "Bank balance", "value": money(bank_balance)},
                {"label": "Receivable", "value": money(receivable_total)},
                {"label": "Payable", "value": money(payable_total)},
                {"label": "Overdue records", "value": str(overdue_records)},
                {"label": "Documents", "value": str(profile.documents.count())},
                {"label": "Employees", "value": str(profile.employees.count())},
            ],
            "fiscalSettings": {
                "mileageRatePerKm": serialized_value(fiscal_settings.mileage_rate_per_km),
                "defaultIrsWithholdingRate": serialized_value(fiscal_settings.default_irs_withholding_rate),
            },
            "resources": [
                {
                    "slug": slug,
                    "title": config["title"],
                    "count": company_resource_queryset(profile, config).count(),
                    "url": f"/tracker/company/{slug}/",
                }
                for slug, config in COMPANY_RESOURCE_CONFIG.items()
                if user_can_access_company_resource(request, profile, config)
            ],
            "recentRecords": [
                company_item_payload(record, COMPANY_RESOURCE_CONFIG["records"])
                for record in profile.financial_records.order_by("-issue_date", "-created_at")[:8]
            ],
        })


class CompanySetupView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request)
        form = CompanyProfileForm(instance=profile)
        return Response({
            "profile": company_profile_payload(profile, request) if profile else None,
            "fields": form_schema(form),
        })

    def post(self, request):
        profile = get_user_company_profile(request)
        form = CompanyProfileForm(request.data, instance=profile)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        profile = form.save(commit=False)
        profile.owner = request.user
        profile.save()
        return Response({"profile": company_profile_payload(profile, request)}, status=status.HTTP_201_CREATED)

    def patch(self, request):
        profile = get_user_company_profile(request)
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        form = CompanyProfileForm(request.data, instance=profile)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        profile = form.save()
        return Response({"profile": company_profile_payload(profile, request)})


class CompanyFiscalSettingsView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_manage_profile")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        settings_obj = get_company_fiscal_settings(profile)
        form = CompanyFiscalSettingsForm(instance=settings_obj)
        return Response({
            "profile": company_profile_payload(profile, request),
            "fields": form_schema(form),
        })

    def patch(self, request):
        profile = get_user_company_profile(request, "can_manage_profile")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        settings_obj = get_company_fiscal_settings(profile)
        empty_form = CompanyFiscalSettingsForm(instance=settings_obj)
        form = CompanyFiscalSettingsForm(company_form_data(request, empty_form), instance=settings_obj)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        form.save()
        return Response({"profile": company_profile_payload(profile, request), "fields": form_schema(form)})


class CompanyResourceListView(APIView):
    def get(self, request, resource):
        config = company_resource_config(resource)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        profile = get_user_company_profile(request, config.get("permission"))
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        if not user_can_access_company_resource(request, profile, config):
            return Response({"detail": "You do not have permission for this company resource."}, status=status.HTTP_403_FORBIDDEN)

        query = (request.query_params.get("q") or "").strip()
        items = list(company_resource_queryset(profile, config).order_by("-pk")[:200])
        search_fields = config.get("search", ())
        if query:
            items = [
                item for item in items
                if any(query.casefold() in str(getattr(item, field, "") or "").casefold() for field in search_fields)
            ]
        return Response({
            "profile": company_profile_payload(profile, request),
            "resource": {
                "slug": resource,
                "title": config["title"],
                "singular": config["singular"],
            },
            "items": [company_item_payload(item, config) for item in items],
        })

    def post(self, request, resource):
        config = company_resource_config(resource)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        profile = get_user_company_profile(request, config.get("permission"))
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        if not user_can_access_company_resource(request, profile, config):
            return Response({"detail": "You do not have permission for this company resource."}, status=status.HTTP_403_FORBIDDEN)
        item, form = save_company_form(config, profile, request)
        if item is None:
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        return Response(company_item_payload(item, config), status=status.HTTP_201_CREATED)


class CompanyResourceFormView(APIView):
    def get(self, request, resource):
        config = company_resource_config(resource)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        profile = get_user_company_profile(request, config.get("permission"))
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        form = company_form_for_config(config, profile)
        return Response({
            "profile": company_profile_payload(profile, request),
            "resource": {
                "slug": resource,
                "title": config["title"],
                "singular": config["singular"],
            },
            "fields": form_schema(form),
        })


class CompanyResourceDetailView(APIView):
    def get_object(self, request, resource, pk):
        config = company_resource_config(resource)
        if not config:
            return None, None, None
        profile = get_user_company_profile(request, config.get("permission"))
        if profile is None:
            return config, None, None
        item = company_resource_queryset(profile, config).filter(pk=pk).first()
        return config, profile, item

    def get(self, request, resource, pk):
        config, profile, item = self.get_object(request, resource, pk)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        if profile is None or item is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        form = company_form_for_config(config, profile, instance=item)
        return Response({
            "profile": company_profile_payload(profile, request),
            "resource": {
                "slug": resource,
                "title": config["title"],
                "singular": config["singular"],
            },
            "item": company_item_payload(item, config),
            "fields": form_schema(form),
        })

    def patch(self, request, resource, pk):
        config, profile, item = self.get_object(request, resource, pk)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        if profile is None or item is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        item, form = save_company_form(config, profile, request, instance=item)
        if item is None:
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        return Response(company_item_payload(item, config))

    def delete(self, request, resource, pk):
        config, profile, item = self.get_object(request, resource, pk)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        if profile is None or item is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        delete_company_instances([item])
        return Response(status=status.HTTP_204_NO_CONTENT)
