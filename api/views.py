import json
import os
from datetime import date, datetime, timedelta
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
    CompanyMileageExpense,
    CompanyMembership,
    CompanyMembershipInvitation,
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
    CompanyBankStatementImportForm,
    CompanyCounterpartyForm,
    CompanyDocumentForm,
    CompanyEmployeeForm,
    CompanyExpenseCategoryRuleForm,
    CompanyFinancialRecordForm,
    CompanyFiscalSettingsForm,
    CompanyMileageExpenseForm,
    CompanyMembershipInvitationForm,
    CompanyMembershipForm,
    CompanyProfileForm,
    CompanyTaxObligationForm,
    CompanyVehicleForm,
    GoalForm,
    SubscriptionForm,
    TransactionForm,
)
from tracker.views import (
    add_months,
    allocate_weighted_amount,
    activity_target_url,
    as_money as decimal_money,
    bank_line_abs_amount,
    bank_line_match_candidates,
    bank_statement_fingerprint,
    build_company_cashflow,
    build_expense_breakdown,
    build_mileage_context,
    build_member_relations_for_user,
    build_settlement_plan,
    build_team_debt_snapshot,
    company_month_bounds,
    clamp_day,
    company_access_context,
    delete_company_instances,
    execute_company_financial_record,
    find_company_counterparty_by_nif,
    get_company_fiscal_settings,
    get_user_company_profile,
    parse_bank_statement_csv,
    model_table_exists,
    normalize_split_mode,
    parse_decimal_input,
    parse_non_negative_number,
    qr_invoice_series,
    qr_payment_method_label,
    settlement_storage_ready,
    sync_company_activities,
)
from tracker.company_qr import infer_vat_treatment, parse_portuguese_fiscal_qr
from tracker.fiscal_portugal import (
    calculate_autonomous_tax_breakdown,
    calculate_irc_breakdown,
    calculate_payroll_breakdown,
    calculate_transaction_breakdown,
    company_tax_period_summary,
    fiscal_settings_snapshot,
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


def decimal_string(value, quantizer="0.01"):
    decimal_value = Decimal(value or ZERO)
    quant = Decimal(quantizer)
    return f"{decimal_value.quantize(quant):f}"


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
    pending_company_invitations = 0
    try:
        unread_expense_alerts = TeamExpenseAlert.objects.filter(
            recipient=user,
            is_read=False,
        ).count()
        pending_settlement_confirmations = TeamSettlement.objects.filter(
            to_user=user,
            status=TeamSettlement.STATUS_PENDING,
        ).count()
        pending_company_invitations = CompanyMembershipInvitation.objects.filter(
            invited_user=user,
            status=CompanyMembershipInvitation.STATUS_PENDING,
        ).count()
    except Exception:
        unread_expense_alerts = 0
        pending_settlement_confirmations = 0
        pending_company_invitations = 0

    return {
        "teamNotificationsUnreadCount": unread_expense_alerts + pending_settlement_confirmations + pending_company_invitations,
        "unreadExpenseAlerts": unread_expense_alerts,
        "pendingSettlementConfirmations": pending_settlement_confirmations,
        "pendingCompanyInvitations": pending_company_invitations,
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
    allowed_filters = {"all", "unread", "expenses", "settlements", "invitations"}
    if active_filter not in allowed_filters:
        active_filter = "all"

    feed_items = []
    unread_expense_count = 0
    pending_settlement_confirmations_count = 0
    pending_company_invitations_count = 0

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

    invitation_items = []
    try:
        invitation_qs = (
            CompanyMembershipInvitation.objects
            .filter(invited_user=request.user)
            .select_related("profile", "invited_by", "invited_user")
            .order_by("-created_at")
        )
        pending_company_invitations_count = invitation_qs.filter(
            status=CompanyMembershipInvitation.STATUS_PENDING,
        ).count()
        if active_filter == "unread":
            invitation_qs = invitation_qs.filter(status=CompanyMembershipInvitation.STATUS_PENDING)
        invitation_items = list(invitation_qs[:120])
    except (ProgrammingError, OperationalError):
        invitation_items = []
        pending_company_invitations_count = 0

    if active_filter in {"all", "unread", "invitations"}:
        for invitation in invitation_items:
            is_pending = invitation.status == CompanyMembershipInvitation.STATUS_PENDING
            feed_items.append({
                "kind": "company-invitation",
                "id": invitation.id,
                "createdAt": datetime_value(invitation.created_at),
                "isUnread": is_pending,
                "profileName": str(invitation.profile.display_name),
                "invitedByUsername": invitation.invited_by.username if invitation.invited_by else "",
                "accessRoleLabel": invitation.get_access_role_display(),
                "status": invitation.status,
                "canRespond": is_pending,
                "deepLink": reverse("user:edit_profile"),
            })

    feed_items.sort(key=lambda item: item["createdAt"] or "", reverse=True)
    paginator = Paginator(feed_items, 20)
    feed_page = paginator.get_page(request.query_params.get("page", 1))
    return {
        "activeFilter": active_filter,
        "items": list(feed_page.object_list),
        "unreadExpenseCount": unread_expense_count,
        "pendingSettlementConfirmationsCount": pending_settlement_confirmations_count,
        "pendingCompanyInvitationsCount": pending_company_invitations_count,
        "unreadTotalCount": unread_expense_count + pending_settlement_confirmations_count + pending_company_invitations_count,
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
        "create_form": CompanyMembershipInvitationForm,
        "permission": "can_manage_members",
        "profile_form": True,
        "search": ("access_role", "notes"),
    },
}


def serialized_value(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, indent=2, ensure_ascii=False)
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


COMPANY_FIELD_HELP_KEYS = {
    "category_rule": "company_form_category_rule_hint",
    "amount_without_vat": "company_form_amount_hint",
    "document": "company_form_document_hint",
    "service_kind": "company_form_service_kind_hint",
    "recurrence": "company_form_recurrence_hint",
    "extracted_total": "company_form_extracted_total_hint",
    "workspace": "company_form_workspace_hint",
    "user_identifier": "company_member_identifier_help",
    "access_role": "company_member_role_help",
    "employee": "company_member_employee_help",
    "create_employee_record": "company_member_employee_record_help",
    "kilometers": "company_mileage_kilometers_help",
    "rate_per_km": "company_mileage_rate_help",
    "bank_account": "company_mileage_bank_help",
    "fiscal_year": "company_fiscal_year_help",
    "mileage_rate_per_km": "company_fiscal_mileage_rate_help",
    "mileage_tax_exempt_rate_per_km": "company_fiscal_mileage_exempt_help",
    "employee_social_security_rate": "company_fiscal_employee_ss_help",
    "employer_social_security_rate": "company_fiscal_employer_ss_help",
    "manager_employee_social_security_rate": "company_fiscal_manager_employee_ss_help",
    "manager_employer_social_security_rate": "company_fiscal_manager_employer_ss_help",
    "default_irs_withholding_rate": "company_fiscal_default_irs_help",
    "other_payment_withholding_rate": "company_fiscal_other_withholding_help",
    "irc_standard_rate": "company_fiscal_irc_standard_help",
    "irc_sme_reduced_rate": "company_fiscal_irc_sme_help",
    "irc_sme_threshold": "company_fiscal_irc_threshold_help",
    "municipal_surcharge_rate": "company_fiscal_municipal_surcharge_help",
    "vat_rate_options": "company_fiscal_vat_options_help",
    "withholding_rate_options": "company_fiscal_withholding_options_help",
    "state_surcharge_brackets": "company_fiscal_state_surcharge_help",
    "autonomous_taxation_rates": "company_fiscal_autonomous_rates_help",
    "stamp_duty_rates": "company_fiscal_stamp_duty_help",
    "transaction_tax_defaults": "company_fiscal_transaction_defaults_help",
    "tax_deadline_rules": "company_fiscal_deadline_rules_help",
    "tax_payment_entities": "company_fiscal_payment_entities_help",
    "payment_entity": "company_fiscal_payment_entity_help",
    "responsible_party": "company_fiscal_responsible_party_help",
    "calculation_basis": "company_fiscal_calculation_basis_help",
    "legal_reference": "company_fiscal_legal_reference_help",
}


def form_schema(form, translations=None):
    translations = translations or {}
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
        label = translations.get(f"company_field_{name}", str(field.label or name.replace("_", " ").title()))
        help_text = str(field.help_text or "")
        help_key = COMPANY_FIELD_HELP_KEYS.get(name)
        if help_key:
            help_text = translations.get(help_key, help_text)
        fields.append({
            "name": name,
            "label": label,
            "type": field_type(field),
            "required": field.required,
            "value": value,
            "choices": field_choices(field),
            "helpText": help_text,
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


def company_invitation_payload(invitation):
    return {
        "id": invitation.pk,
        "profileId": invitation.profile_id,
        "profileName": str(invitation.profile.display_name),
        "invitedUsername": invitation.invited_user.username,
        "invitedIdentifier": str(invitation.invited_identifier or ""),
        "invitedByUsername": invitation.invited_by.username if invitation.invited_by else "",
        "accessRole": invitation.access_role,
        "accessRoleLabel": invitation.get_access_role_display(),
        "status": invitation.status,
        "createdAt": datetime_value(invitation.created_at),
        "respondedAt": datetime_value(invitation.responded_at),
    }


def company_invitation_item_payload(invitation):
    return {
        "id": invitation.pk,
        "title": invitation.invited_user.username,
        "subtitle": f"{invitation.get_access_role_display()} invitation pending",
        "amount": "",
        "createdAt": datetime_value(invitation.created_at),
        "updatedAt": datetime_value(invitation.responded_at),
        "isActive": invitation.status == CompanyMembershipInvitation.STATUS_PENDING,
    }


def company_form_for_config(config, profile, data=None, files=None, instance=None, creating=False, invited_by=None):
    kwargs = {}
    if config.get("profile_form"):
        kwargs["profile"] = profile
    if creating and config.get("create_form"):
        kwargs["invited_by"] = invited_by
    form_class = config["create_form"] if creating and config.get("create_form") else config["form"]
    if data is not None:
        return form_class(data, files=files, instance=instance, **kwargs)
    return form_class(instance=instance, **kwargs)


def company_form_data(request, form):
    data = request.data.copy()
    for name, field in form.fields.items():
        if isinstance(field.widget, forms.CheckboxInput) and name not in data:
            data[name] = False
    return data


def save_company_form(config, profile, request, instance=None):
    creating = instance is None
    empty_form = company_form_for_config(config, profile, instance=instance, creating=creating, invited_by=request.user)
    form = company_form_for_config(
        config,
        profile,
        data=company_form_data(request, empty_form),
        files=request.FILES or None,
        instance=instance,
        creating=creating,
        invited_by=request.user,
    )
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
        transaction_date = subscription.get_next_transaction_date()
        subscription.renew()
        Transaction.objects.create(
            user=subscription.user,
            category=subscription.category,
            amount=subscription.amount,
            description=subscription.name,
            transaction_type="add" if subscription.category == "salary" else "expense",
            date=transaction_date or now(),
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
        invitations = (
            CompanyMembershipInvitation.objects
            .filter(invited_user=request.user, status=CompanyMembershipInvitation.STATUS_PENDING)
            .select_related("profile", "invited_by", "invited_user")
            .order_by("-created_at")
        )
        return Response({
            "user": user_payload(request.user),
            "profilePictureChoices": get_profile_pictures(),
            "languageChoices": choice_payload(request.user.LANGUAGES),
            "companyInvitations": [company_invitation_payload(invitation) for invitation in invitations],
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


class CompanyInvitationRespondView(APIView):
    def post(self, request, pk):
        invitation = get_object_or_404(
            CompanyMembershipInvitation.objects.select_related("profile", "invited_user", "invited_by", "employee"),
            pk=pk,
            invited_user=request.user,
        )
        action = (request.data.get("action") or "").strip().lower()
        try:
            if action == "accept":
                membership = invitation.accept(request.user)
                return Response({
                    "invitation": company_invitation_payload(invitation),
                    "companyAccess": company_access(request.user),
                    "membershipId": membership.pk if membership else None,
                })
            if action == "decline":
                invitation.decline(request.user)
                return Response({"invitation": company_invitation_payload(invitation)})
        except ValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Choose accept or decline."}, status=status.HTTP_400_BAD_REQUEST)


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


def company_period_from_request(request):
    today = now().date()
    year = today.year
    month = today.month
    try:
        if request.query_params.get("year"):
            year = int(request.query_params["year"])
        if request.query_params.get("month"):
            month = int(request.query_params["month"])
    except (TypeError, ValueError):
        year = today.year
        month = today.month
    if year < 2020 or year > 2100:
        year = today.year
    if month < 1 or month > 12:
        month = today.month
    period_start, period_end = company_month_bounds(year, month)
    return year, month, period_start, period_end


def company_display(item, field_name, fallback=""):
    display = getattr(item, f"get_{field_name}_display", None)
    if callable(display):
        return str(display())
    return str(getattr(item, field_name, fallback) or fallback)


def company_record_payload(record):
    return {
        "id": record.pk,
        "title": str(record.description or ""),
        "description": str(record.description or ""),
        "recordType": record.record_type,
        "recordTypeLabel": company_display(record, "record_type", record.record_type),
        "category": record.category or "",
        "costCenter": record.cost_center or "",
        "issueDate": date_value(record.issue_date),
        "dueDate": date_value(record.due_date),
        "paymentDate": date_value(record.payment_date),
        "counterparty": str(record.counterparty.name) if record.counterparty else "",
        "bankAccount": str(record.bank_account.label) if record.bank_account else "",
        "documentId": record.document_id,
        "paymentStatus": record.payment_status,
        "paymentStatusLabel": company_display(record, "payment_status", record.payment_status),
        "accountingStatus": record.accounting_status,
        "accountingStatusLabel": company_display(record, "accounting_status", record.accounting_status),
        "amountWithoutVat": money(record.amount_without_vat),
        "vatAmount": money(record.vat_amount),
        "withholdingAmount": money(record.withholding_amount),
        "totalAmount": money(record.total_amount),
        "isScheduled": bool(record.is_scheduled),
        "scheduledFor": date_value(record.scheduled_for),
        "isReconciled": bool(record.bank_reconciled_at),
        "fiscalBreakdown": record.fiscal_breakdown or {},
        "url": f"/tracker/company/records/{record.pk}/",
    }


def company_document_payload(document):
    amount = document.extracted_total or ZERO
    return {
        "id": document.pk,
        "title": str(document.title or ""),
        "documentType": document.document_type,
        "documentTypeLabel": company_display(document, "document_type", document.document_type),
        "category": document.category or "",
        "counterparty": str(document.counterparty.name) if document.counterparty else "",
        "issueDate": date_value(document.issue_date),
        "invoiceNumber": document.invoice_number or "",
        "extractedSupplierNif": document.extracted_supplier_nif or "",
        "extractedTotal": money(amount),
        "status": document.status,
        "statusLabel": company_display(document, "status", document.status),
        "accountingStatus": document.accounting_status,
        "accountingStatusLabel": company_display(document, "accounting_status", document.accounting_status),
        "workspace": document.workspace,
        "url": f"/tracker/company/documents/{document.pk}/",
    }


def company_bank_account_payload(account):
    return {
        "id": account.pk,
        "label": str(account.label or ""),
        "bankName": str(account.bank_name or ""),
        "iban": str(account.iban or ""),
        "currentBalance": money(account.current_balance),
        "isDefault": bool(account.is_default),
        "url": f"/tracker/company/bank-accounts/{account.pk}/",
    }


def company_mileage_payload(mileage):
    return {
        "id": mileage.pk,
        "employee": str(mileage.employee),
        "employeeId": mileage.employee_id,
        "vehicle": str(mileage.vehicle),
        "vehicleId": mileage.vehicle_id,
        "tripDate": date_value(mileage.trip_date),
        "origin": str(mileage.origin or ""),
        "destination": str(mileage.destination or ""),
        "purpose": str(mileage.purpose or ""),
        "kilometers": decimal_string(mileage.kilometers),
        "ratePerKm": decimal_string(mileage.rate_per_km, "0.0001"),
        "totalAmount": money(mileage.total_amount),
        "bankAccountId": mileage.bank_account_id,
        "record": company_record_payload(mileage.financial_record) if mileage.financial_record else None,
    }


def company_mileage_options_payload(profile, fiscal_settings):
    default_rate = fiscal_settings.mileage_rate_per_km or ZERO
    return {
        "employees": [
            {"id": employee.pk, "label": str(employee)}
            for employee in profile.employees.filter(is_active=True).order_by("name")
        ],
        "vehicles": [
            {
                "id": vehicle.pk,
                "label": str(vehicle),
                "plate": str(vehicle.plate or ""),
                "defaultRatePerKm": decimal_string(vehicle.default_rate_per_km or default_rate, "0.0001"),
            }
            for vehicle in profile.vehicles.filter(is_active=True).order_by("label")
        ],
        "bankAccounts": [company_bank_account_payload(account) for account in profile.bank_accounts.all()],
        "defaultRatePerKm": decimal_string(default_rate, "0.0001"),
    }


def company_obligation_payload(obligation):
    return {
        "id": obligation.pk,
        "title": str(obligation.title or ""),
        "type": obligation.obligation_type,
        "typeLabel": company_display(obligation, "obligation_type", obligation.obligation_type),
        "dueDate": date_value(obligation.due_date),
        "status": obligation.status,
        "statusLabel": company_display(obligation, "status", obligation.status),
        "estimatedAmount": money(obligation.estimated_amount),
        "finalAmount": money(obligation.final_amount),
        "calculationKey": obligation.calculation_key or "",
        "paymentEntity": obligation.payment_entity or "",
        "responsibleParty": obligation.responsible_party or "",
        "calculationBasis": obligation.calculation_basis or "",
        "legalReference": obligation.legal_reference or "",
        "url": f"/tracker/company/obligations/{obligation.pk}/edit/",
    }


def fiscal_due_date_for_key(profile, settings_obj, key, period_start):
    snapshot = fiscal_settings_snapshot(settings_obj)
    deadlines = snapshot["taxDeadlineRules"]
    next_month = add_months(period_start, 1)
    second_month = add_months(period_start, 2)
    if key == "vat":
        day = int(deadlines.get("vat_payment_day_second_month") or 25)
        return clamp_day(second_month.year, second_month.month, day)
    if key == "social_security":
        day = int(deadlines.get("social_security_day_next_month") or 20)
        return clamp_day(next_month.year, next_month.month, day)
    if key == "withholding":
        day = int(deadlines.get("withholding_day_next_month") or 20)
        return clamp_day(next_month.year, next_month.month, day)
    if key.startswith("stamp_duty"):
        day = int(deadlines.get("stamp_duty_day_next_month") or 20)
        return clamp_day(next_month.year, next_month.month, day)
    if key == "irc_estimate":
        payment_months = deadlines.get("irc_payment_on_account_months") or [7, 9, 12]
        month = int(payment_months[-1] if payment_months else 12)
        return clamp_day(period_start.year, month, 15)
    if key.startswith("autonomous_taxation"):
        return clamp_day(period_start.year, 12, 15)
    return clamp_day(next_month.year, next_month.month, 20)


def company_fiscal_obligation_type(key):
    if key == "vat":
        return "vat"
    if key == "social_security":
        return "social_security"
    if key == "withholding":
        return "withholding"
    if key.startswith("stamp_duty"):
        return "stamp_duty"
    if key.startswith("autonomous_taxation"):
        return "irc"
    if key == "irc_estimate":
        return "irc"
    return "other"


def create_company_fiscal_obligations(profile, settings_obj, period_summary):
    period = period_summary["period"]
    period_start = date.fromisoformat(period["start"])
    period_end = date.fromisoformat(period["end"])
    created = []
    for item in period_summary["obligations"]:
        amount = Decimal(str(item.get("amount") or "0.00"))
        if amount <= ZERO:
            continue
        obligation_type = company_fiscal_obligation_type(item["key"])
        due_date = fiscal_due_date_for_key(profile, settings_obj, item["key"], period_start)
        existing = CompanyTaxObligation.objects.filter(
            profile=profile,
            obligation_type=obligation_type,
            period_start=period_start,
            period_end=period_end,
            due_date=due_date,
            calculation_key=item["key"],
        ).first()
        if existing:
            continue
        responsible = "accountant" if obligation_type in {"vat", "irc"} else "owner"
        obligation = CompanyTaxObligation.objects.create(
            profile=profile,
            obligation_type=obligation_type,
            title=item["label"],
            calculation_key=item["key"],
            period_start=period_start,
            period_end=period_end,
            due_date=due_date,
            responsible=responsible,
            estimated_amount=amount,
            payment_entity=item.get("entity", ""),
            responsible_party=item.get("responsibleParty", ""),
            calculation_basis=item.get("notes", ""),
            legal_reference="Configuravel nas definicoes fiscais da empresa.",
            notes=item.get("notes", ""),
        )
        created.append(obligation)
    return created


def company_fiscal_calculator_payload(request, profile, settings_obj, year=None, month=None):
    period_summary = company_tax_period_summary(profile, settings_obj, year=year, month=month)
    recent_records = (
        profile.financial_records
        .select_related("counterparty", "bank_account", "document")
        .order_by("-issue_date", "-created_at")[:12]
    )
    return {
        "profile": company_profile_payload(profile, request),
        "settings": fiscal_settings_snapshot(settings_obj),
        "periodSummary": period_summary,
        "recentRecords": [company_record_payload(record) for record in recent_records],
        "calculatorKinds": [
            {"code": "transaction", "label": "Transacao"},
            {"code": "payroll", "label": "Salario"},
            {"code": "irc", "label": "IRC"},
            {"code": "autonomous_taxation", "label": "Tributacao autonoma"},
        ],
    }


def company_activity_payload(activity):
    return {
        "id": activity.pk,
        "summary": str(activity.summary or ""),
        "activityType": activity.activity_type,
        "activityTypeLabel": company_display(activity, "activity_type", activity.activity_type),
        "targetType": activity.target_type,
        "targetId": activity.target_id,
        "dueDate": date_value(activity.due_date),
        "status": activity.status,
        "url": activity_target_url(activity),
    }


def company_stat(label, value, icon="", is_count=False):
    return {
        "label": label,
        "value": str(value) if is_count else money(value),
        "icon": icon,
        "isCount": is_count,
    }


def company_dashboard_payload(request, profile):
    language, translations = translations_for_language(getattr(request.user, "language", "en"))
    year, month, period_start, period_end = company_period_from_request(request)
    today = now().date()
    records = (
        profile.financial_records
        .filter(issue_date__range=[period_start, period_end])
        .select_related("counterparty", "bank_account", "document")
    )
    income_total = records.filter(record_type="income").aggregate(total=coalesced_sum("total_amount"))["total"]
    expense_total = records.filter(record_type__in=["expense", "payroll", "tax"]).aggregate(total=coalesced_sum("total_amount"))["total"]
    result_total = income_total - expense_total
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
    vat_liquidated = records.filter(record_type="income").aggregate(total=coalesced_sum("vat_amount"))["total"]
    vat_deductible = records.filter(record_type="expense").aggregate(total=coalesced_sum("vat_amount"))["total"]
    estimated_vat = ZERO if profile.vat_exempt else decimal_money(vat_liquidated - vat_deductible)
    missing_documents_count = (
        profile.financial_records
        .filter(record_type__in=["expense", "payroll", "tax"], document__isnull=True)
        .exclude(payment_status="draft")
        .count()
    )
    unreviewed_documents_count = profile.documents.filter(
        Q(status="to_review") | Q(accounting_status="to_review")
    ).count()
    critical_obligations = (
        profile.tax_obligations
        .filter(due_date__lte=today + timedelta(days=15), status__in=["pending", "preparing"])
        .order_by("due_date")[:6]
    )
    upcoming_obligations = (
        profile.tax_obligations
        .filter(Q(due_date__gte=today) | Q(status__in=["pending", "preparing", "late"]))
        .select_related("associated_document")
        .order_by("due_date")[:8]
    )
    sync_company_activities(profile, request.user)
    open_activities = profile.activities.filter(status="open")
    activity_late_count = open_activities.filter(due_date__lt=today).count()
    activity_due_count = open_activities.filter(due_date=today).count()
    to_reconcile_count = profile.bank_statement_lines.filter(status="unmatched").count()
    scheduled_records = (
        profile.financial_records
        .filter(is_scheduled=True)
        .exclude(calculation_source="mileage")
        .exclude(payment_status__in=["paid", "cancelled"])
        .select_related("counterparty", "bank_account")
        .order_by("scheduled_for", "due_date", "issue_date")
    )
    fiscal_settings_obj = get_company_fiscal_settings(profile)
    fiscal_period_summary = company_tax_period_summary(profile, fiscal_settings_obj, year=year, month=month)
    return {
        "profile": company_profile_payload(profile, request),
        "needsSetup": False,
        "period": {
            "year": year,
            "month": month,
            "start": date_value(period_start),
            "end": date_value(period_end),
            "label": f"{month:02d}/{year}",
        },
        "stats": [
            company_stat("Bank balance", bank_balance, "account_balance"),
            company_stat("Receivable", receivable_total, "call_received"),
            company_stat("Payable", payable_total, "call_made"),
            company_stat("Month result", result_total, "monitoring"),
            company_stat("Month income", income_total, "trending_up"),
            company_stat("Month expenses", expense_total, "trending_down"),
            company_stat("Estimated VAT", estimated_vat, "receipt_long"),
            company_stat("Docs to review", unreviewed_documents_count, "draft", True),
            company_stat("To reconcile", to_reconcile_count, "rule", True),
            company_stat("Due activities", activity_late_count + activity_due_count, "assignment_late", True),
        ],
        "alerts": {
            "missingDocumentsCount": missing_documents_count,
            "criticalObligations": [company_obligation_payload(item) for item in critical_obligations],
            "activityLateCount": activity_late_count,
            "activityDueCount": activity_due_count,
            "toReconcileCount": to_reconcile_count,
            "scheduledRecordsCount": scheduled_records.count(),
        },
        "cashflowProjection": [
            {"days": item["days"], "amount": money(item["amount"])}
            for item in build_company_cashflow(profile, bank_balance, today)
        ],
        "bankAccounts": [
            company_bank_account_payload(account)
            for account in profile.bank_accounts.all()[:4]
        ],
        "recentRecords": [
            company_record_payload(record)
            for record in profile.financial_records.select_related("counterparty", "document", "bank_account").order_by("-issue_date", "-created_at")[:10]
        ],
        "recentDocuments": [
            company_document_payload(document)
            for document in profile.documents.select_related("counterparty").order_by("-created_at")[:8]
        ],
        "scheduledRecords": [
            company_record_payload(record)
            for record in scheduled_records[:8]
        ],
        "upcomingObligations": [company_obligation_payload(item) for item in upcoming_obligations],
        "activityPreview": [
            company_activity_payload(activity)
            for activity in open_activities.order_by("due_date", "-created_at")[:6]
        ],
        "expenseBreakdown": build_expense_breakdown(records, translations),
        "fiscalSettings": {
            "mileageRatePerKm": serialized_value(fiscal_settings_obj.mileage_rate_per_km),
            "vatPeriodicity": profile.vat_periodicity,
            "language": language,
        },
        "fiscalPeriodSummary": fiscal_period_summary,
        "resources": [
            {
                "slug": slug,
                "title": config["title"],
                "singular": config["singular"],
                "count": company_resource_queryset(profile, config).count(),
                "url": f"/tracker/company/{slug}/",
            }
            for slug, config in COMPANY_RESOURCE_CONFIG.items()
            if user_can_access_company_resource(request, profile, config)
        ],
    }


def reconciliation_line_payload(line):
    return {
        "id": line.pk,
        "label": str(line.label or ""),
        "reference": str(line.reference or ""),
        "transactionDate": date_value(line.transaction_date),
        "amount": money(line.amount),
        "absoluteAmount": money(bank_line_abs_amount(line)),
        "isInflow": line.amount > ZERO,
        "bankAccount": str(line.bank_account.label) if line.bank_account else "",
        "status": line.status,
        "matchedRecord": company_record_payload(line.matched_record) if line.matched_record else None,
    }


def reconciliation_payload(request, profile):
    unmatched_lines = (
        profile.bank_statement_lines
        .filter(status="unmatched")
        .select_related("bank_account")
        .order_by("-transaction_date", "-imported_at")[:20]
    )
    matched_lines = (
        profile.bank_statement_lines
        .filter(status="matched")
        .select_related("bank_account", "matched_record", "matched_record__counterparty", "matched_record__bank_account")
        .order_by("-matched_at")[:12]
    )
    return {
        "profile": company_profile_payload(profile, request),
        "bankAccounts": [
            company_bank_account_payload(account)
            for account in profile.bank_accounts.all()
        ],
        "unmatchedCount": profile.bank_statement_lines.filter(status="unmatched").count(),
        "matchedCount": profile.bank_statement_lines.filter(status="matched").count(),
        "ignoredCount": profile.bank_statement_lines.filter(status="ignored").count(),
        "lineRows": [
            {
                "line": reconciliation_line_payload(line),
                "candidates": [
                    {
                        "record": company_record_payload(candidate["record"]),
                        "score": candidate["score"],
                    }
                    for candidate in bank_line_match_candidates(line)
                ],
            }
            for line in unmatched_lines
        ],
        "matchedLines": [reconciliation_line_payload(line) for line in matched_lines],
    }


class CompanyOverviewView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request)
        if profile is None:
            return Response({
                "profile": None,
                "needsSetup": True,
                "resources": [],
            })
        return Response(company_dashboard_payload(request, profile))


class CompanyReceiptScanView(APIView):
    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        if not user_can_access_company_resource(request, profile, COMPANY_RESOURCE_CONFIG["records"]):
            return Response({"detail": "You do not have permission to create company records."}, status=status.HTTP_403_FORBIDDEN)

        qr_payload = (request.data.get("qr_payload") or "").strip()
        receipt_photo = request.FILES.get("receipt_photo")
        if not qr_payload:
            return Response({
                "detail": "Paste or scan a fiscal QR payload first.",
                "errors": {"qr_payload": ["QR payload is required."]},
            }, status=status.HTTP_400_BAD_REQUEST)
        if not receipt_photo:
            return Response({
                "detail": "Attach a receipt photo before creating the record.",
                "errors": {"receipt_photo": ["Receipt photo is required."]},
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            parsed_qr = parse_portuguese_fiscal_qr(qr_payload)
        except ValueError:
            return Response({
                "detail": "The QR payload could not be read as a Portuguese fiscal invoice QR code.",
                "errors": {"qr_payload": ["Invalid fiscal QR payload."]},
            }, status=status.HTTP_400_BAD_REQUEST)

        language, translations = translations_for_language(getattr(request.user, "language", "en"))
        issue_date = parsed_qr.issue_date or date.today()
        with db_transaction.atomic():
            counterparty = find_company_counterparty_by_nif(profile, parsed_qr.issuer_nif)
            if counterparty is None and parsed_qr.issuer_nif:
                counterparty = CompanyCounterparty.objects.create(
                    profile=profile,
                    kind="supplier",
                    name=translations.get("company_qr_supplier_name", "Supplier NIF {nif}").format(nif=parsed_qr.issuer_nif),
                    nif=parsed_qr.issuer_nif,
                )

            invoice_reference = (
                parsed_qr.invoice_number
                or parsed_qr.atcud
                or parsed_qr.issuer_nif
                or issue_date.isoformat()
            )
            category = translations.get("company_qr_category_received_invoice", "Received invoice")
            document = CompanyDocument.objects.create(
                profile=profile,
                uploaded_by=request.user,
                title=translations.get("company_qr_document_title", "Invoice {number}").format(number=invoice_reference),
                file=receipt_photo,
                document_type="received_invoice",
                category=category,
                counterparty=counterparty,
                issue_date=issue_date,
                invoice_number=parsed_qr.invoice_number,
                extracted_supplier_nif=parsed_qr.issuer_nif,
                extracted_total=parsed_qr.total_amount,
                status="to_review",
                accounting_status="to_review",
                notes=translations.get("company_qr_document_note", "Created from fiscal QR scan."),
            )
            fiscal_settings = get_company_fiscal_settings(profile)
            fiscal_breakdown = calculate_transaction_breakdown(
                record_type="expense",
                amount_without_vat=parsed_qr.amount_without_vat,
                vat_rate=parsed_qr.vat_rate,
                withholding_rate=ZERO,
                vat_treatment=infer_vat_treatment(parsed_qr.vat_rate, "operational"),
                service_kind="operational",
                settings=fiscal_settings,
            )
            record = CompanyFinancialRecord.objects.create(
                profile=profile,
                created_by=request.user,
                record_type="expense",
                description=translations.get("company_qr_record_description", "Invoice {number}").format(number=invoice_reference),
                counterparty=counterparty,
                issue_date=issue_date,
                due_date=issue_date,
                payment_date=issue_date,
                amount_without_vat=parsed_qr.amount_without_vat,
                vat_amount=parsed_qr.vat_amount,
                withholding_amount=ZERO,
                total_amount=parsed_qr.total_amount,
                category=category,
                service_kind="operational",
                is_medical_act=False,
                vat_treatment=infer_vat_treatment(parsed_qr.vat_rate, "operational"),
                invoice_number=parsed_qr.invoice_number,
                series=qr_invoice_series(parsed_qr.invoice_number),
                payment_method=qr_payment_method_label(translations, parsed_qr.payment_method_code),
                document=document,
                payment_status="paid",
                accounting_status="to_review",
                fiscal_breakdown=fiscal_breakdown,
                notes=translations.get(
                    "company_qr_record_note",
                    "Supplier NIF: {supplier_nif}; Buyer NIF: {buyer_nif}; ATCUD: {atcud}; Payment IBAN: {payment_iban}.",
                ).format(
                    supplier_nif=parsed_qr.issuer_nif or "-",
                    buyer_nif=parsed_qr.buyer_nif or "-",
                    atcud=parsed_qr.atcud or "-",
                    payment_iban=parsed_qr.payment_iban or "-",
                ),
            )

        return Response({
            "record": company_record_payload(record),
            "document": company_document_payload(document),
            "language": language,
            "nextUrl": f"/tracker/company/records/{record.pk}/",
        }, status=status.HTTP_201_CREATED)


class CompanyBankReconciliationView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        return Response(reconciliation_payload(request, profile))

    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)

        action = request.data.get("action") or "import"
        if action == "import":
            form = CompanyBankStatementImportForm(request.data, request.FILES, profile=profile)
            if not form.is_valid():
                return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
            bank_account = form.cleaned_data.get("bank_account")
            created_count = 0
            skipped_count = 0
            try:
                parsed_rows = list(parse_bank_statement_csv(form.cleaned_data["statement_file"]))
            except UnicodeDecodeError:
                parsed_rows = None
            if parsed_rows is None:
                return Response({"detail": "Upload a valid CSV bank statement file."}, status=status.HTTP_400_BAD_REQUEST)
            for row in parsed_rows:
                fingerprint = bank_statement_fingerprint(profile, bank_account, row)
                _line, created = profile.bank_statement_lines.get_or_create(
                    import_fingerprint=fingerprint,
                    defaults={
                        "bank_account": bank_account,
                        "transaction_date": row["transaction_date"],
                        "label": row["label"],
                        "reference": row["reference"],
                        "amount": row["amount"],
                    },
                )
                if created:
                    created_count += 1
                else:
                    skipped_count += 1
            payload = reconciliation_payload(request, profile)
            payload["message"] = f"Imported {created_count} bank lines, skipped {skipped_count} duplicates."
            return Response(payload, status=status.HTTP_201_CREATED)

        line_id = request.data.get("line_id") or ""
        line = (
            profile.bank_statement_lines
            .filter(pk=line_id)
            .select_related("matched_record", "bank_account")
            .first()
            if str(line_id).isdigit()
            else None
        )
        if line is None:
            return Response({"detail": "Bank line not available."}, status=status.HTTP_404_NOT_FOUND)

        if action == "match":
            record_id = request.data.get("record_id") or ""
            record = (
                profile.financial_records
                .filter(pk=record_id)
                .select_related("bank_account")
                .first()
                if str(record_id).isdigit()
                else None
            )
            if record is None:
                return Response({"detail": "Record not available."}, status=status.HTTP_404_NOT_FOUND)
            if decimal_money(record.total_amount) != bank_line_abs_amount(line):
                return Response({"detail": "The selected record amount does not match the bank line."}, status=status.HTTP_400_BAD_REQUEST)
            with db_transaction.atomic():
                line = profile.bank_statement_lines.select_for_update().get(pk=line.pk)
                record = CompanyFinancialRecord.objects.select_for_update().get(pk=record.pk)
                line.matched_record = record
                line.status = "matched"
                line.matched_at = now()
                line.save(update_fields=["matched_record", "status", "matched_at"])
                update_fields = ["bank_reconciled_at"]
                record.bank_reconciled_at = line.matched_at
                if line.bank_account_id and not record.bank_account_id:
                    record.bank_account = line.bank_account
                    update_fields.append("bank_account")
                if record.payment_status not in {"paid", "cancelled"}:
                    record.payment_status = "paid"
                    record.payment_date = line.transaction_date
                    update_fields.extend(["payment_status", "payment_date"])
                record.save(update_fields=update_fields)
        elif action == "unmatch":
            record = line.matched_record
            line.matched_record = None
            line.status = "unmatched"
            line.matched_at = None
            line.save(update_fields=["matched_record", "status", "matched_at"])
            if record and not record.bank_statement_lines.filter(status="matched").exists():
                record.bank_reconciled_at = None
                record.save(update_fields=["bank_reconciled_at"])
        elif action == "ignore":
            line.matched_record = None
            line.status = "ignored"
            line.matched_at = None
            line.save(update_fields=["matched_record", "status", "matched_at"])
        else:
            return Response({"detail": "Unknown reconciliation action."}, status=status.HTTP_400_BAD_REQUEST)

        return Response(reconciliation_payload(request, profile))


class CompanyScheduledRecordsView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        records = (
            profile.financial_records
            .filter(is_scheduled=True)
            .exclude(calculation_source="mileage")
            .exclude(payment_status__in=["paid", "cancelled"])
            .select_related("counterparty", "bank_account")
            .order_by("scheduled_for", "due_date", "issue_date")[:50]
        )
        projected_delta = sum((record.total_amount if record.record_type == "income" else -record.total_amount for record in records), ZERO)
        return Response({
            "profile": company_profile_payload(profile, request),
            "records": [company_record_payload(record) for record in records],
            "projectedDelta": money(projected_delta),
            "bankAccounts": [company_bank_account_payload(account) for account in profile.bank_accounts.all()],
        })

    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        record_ids = [
            int(raw_id)
            for raw_id in request.data.get("record_ids", [])
            if str(raw_id).isdigit()
        ] if isinstance(request.data.get("record_ids"), list) else [
            int(raw_id)
            for raw_id in str(request.data.get("record_ids", "")).split(",")
            if raw_id.strip().isdigit()
        ]
        fallback_bank_account = None
        fallback_bank_account_id = request.data.get("fallback_bank_account") or ""
        if str(fallback_bank_account_id).isdigit():
            fallback_bank_account = profile.bank_accounts.filter(id=fallback_bank_account_id).first()
        executed_count = 0
        skipped_count = 0
        records = (
            profile.financial_records
            .filter(id__in=record_ids, is_scheduled=True)
            .exclude(calculation_source="mileage")
            .exclude(payment_status__in=["paid", "cancelled"])
            .select_related("bank_account")
        )
        for record in records:
            try:
                execute_company_financial_record(record, bank_account=record.bank_account or fallback_bank_account)
                executed_count += 1
            except ValidationError:
                skipped_count += 1
        return Response({
            "executedCount": executed_count,
            "skippedCount": skipped_count,
        })


class CompanyFiscalCalculatorView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_view_reports")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        settings_obj = get_company_fiscal_settings(profile)
        today = now().date()
        try:
            year = int(request.query_params.get("year", today.year))
            month = int(request.query_params.get("month", today.month))
            if month < 1 or month > 12:
                raise ValueError
        except (TypeError, ValueError):
            year = today.year
            month = today.month
        return Response(company_fiscal_calculator_payload(request, profile, settings_obj, year, month))

    def post(self, request):
        profile = get_user_company_profile(request, "can_view_reports")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        settings_obj = get_company_fiscal_settings(profile)
        action = (request.data.get("action") or "transaction").strip()

        if action == "transaction":
            service_kind = request.data.get("service_kind") or "other"
            vat_rate = request.data.get("vat_rate") or "0.00"
            try:
                vat_rate_decimal = Decimal(str(vat_rate or "0").replace(",", "."))
            except Exception:
                vat_rate_decimal = ZERO
            result = calculate_transaction_breakdown(
                record_type=request.data.get("record_type") or "expense",
                amount_without_vat=request.data.get("amount_without_vat") or "0.00",
                vat_rate=vat_rate,
                withholding_rate=request.data.get("withholding_rate") or "0.00",
                vat_treatment=request.data.get("vat_treatment") or infer_vat_treatment(vat_rate_decimal, service_kind),
                service_kind=service_kind,
                settings=settings_obj,
            )
            return Response({"result": result})

        if action == "payroll":
            payment_kind = request.data.get("payment_kind") or "salary"
            employee_ss_rate = (
                settings_obj.manager_employee_social_security_rate
                if payment_kind == "management"
                else settings_obj.employee_social_security_rate
            )
            employer_ss_rate = (
                settings_obj.manager_employer_social_security_rate
                if payment_kind == "management"
                else settings_obj.employer_social_security_rate
            )
            result = calculate_payroll_breakdown(
                gross_amount=request.data.get("gross_amount") or "0.00",
                taxable_allowances=request.data.get("taxable_allowances") or "0.00",
                non_taxable_allowances=request.data.get("non_taxable_allowances") or "0.00",
                employee_social_security_rate=request.data.get("employee_social_security_rate") or employee_ss_rate,
                employer_social_security_rate=request.data.get("employer_social_security_rate") or employer_ss_rate,
                withholding_rate=request.data.get("withholding_rate") or settings_obj.default_irs_withholding_rate,
                subject_to_social_security=split_post_bool(request.data, "subject_to_social_security", True),
                settings=settings_obj,
            )
            return Response({"result": result})

        if action == "irc":
            result = calculate_irc_breakdown(
                taxable_profit=request.data.get("taxable_profit") or "0.00",
                settings=settings_obj,
                is_sme=split_post_bool(request.data, "is_sme", True),
            )
            return Response({"result": result})

        if action == "autonomous_taxation":
            result = calculate_autonomous_tax_breakdown(
                base_amount=request.data.get("base_amount") or "0.00",
                category=request.data.get("category") or "private_vehicle_kilometres",
                explicit_rate=request.data.get("rate") or None,
                settings=settings_obj,
            )
            return Response({"result": result})

        if action == "seed_period_obligations":
            today = now().date()
            try:
                year = int(request.data.get("year") or today.year)
                month = int(request.data.get("month") or today.month)
                if month < 1 or month > 12:
                    raise ValueError
            except (TypeError, ValueError):
                return Response({"detail": "Invalid fiscal period."}, status=status.HTTP_400_BAD_REQUEST)
            period_summary = company_tax_period_summary(profile, settings_obj, year=year, month=month)
            created = create_company_fiscal_obligations(profile, settings_obj, period_summary)
            return Response({
                "createdCount": len(created),
                "obligations": [company_obligation_payload(obligation) for obligation in created],
                "periodSummary": period_summary,
            }, status=status.HTTP_201_CREATED)

        return Response({"detail": "Unknown fiscal calculator action."}, status=status.HTTP_400_BAD_REQUEST)


class CompanyMileageCalculatorView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        language, translations = translations_for_language(getattr(request.user, "language", "en"))
        fiscal_settings = get_company_fiscal_settings(profile)
        form = CompanyMileageExpenseForm(profile=profile, fiscal_settings=fiscal_settings)
        return Response({
            "profile": company_profile_payload(profile, request),
            "fields": form_schema(form, translations),
            "options": company_mileage_options_payload(profile, fiscal_settings),
            "context": build_mileage_context(profile, translations),
            "employeesCount": profile.employees.filter(is_active=True).count(),
            "vehiclesCount": profile.vehicles.filter(is_active=True).count(),
            "language": language,
        })

    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        language, translations = translations_for_language(getattr(request.user, "language", "en"))
        fiscal_settings = get_company_fiscal_settings(profile)
        empty_form = CompanyMileageExpenseForm(profile=profile, fiscal_settings=fiscal_settings)
        form = CompanyMileageExpenseForm(company_form_data(request, empty_form), profile=profile, fiscal_settings=fiscal_settings)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)

        with db_transaction.atomic():
            mileage = form.save(commit=False)
            mileage.profile = profile
            mileage.total_amount = decimal_money(mileage.kilometers * mileage.rate_per_km)
            mileage.save()
            mileage_breakdown = calculate_transaction_breakdown(
                record_type="expense",
                amount_without_vat=mileage.total_amount,
                vat_rate=ZERO,
                withholding_rate=ZERO,
                vat_treatment="not_subject",
                service_kind="operational",
                settings=fiscal_settings,
            )
            mileage_breakdown["relatedCalculations"] = [
                calculate_autonomous_tax_breakdown(
                    base_amount=mileage.total_amount,
                    category="private_vehicle_kilometres",
                    settings=fiscal_settings,
                )
            ]
            record = CompanyFinancialRecord.objects.create(
                profile=profile,
                created_by=request.user,
                record_type="expense",
                description=f"{translations['company_mileage_record_prefix']} - {mileage.employee} - {mileage.purpose}"[:220],
                issue_date=mileage.trip_date,
                due_date=mileage.trip_date,
                payment_date=mileage.trip_date,
                amount_without_vat=mileage.total_amount,
                total_amount=mileage.total_amount,
                category=translations["company_category_travel"],
                cost_center=translations["company_vehicle"],
                service_kind="operational",
                payment_method=translations["company_mileage_short"],
                bank_account=mileage.bank_account,
                payment_status="paid",
                calculation_source="mileage",
                calculation_source_id=mileage.id,
                fiscal_breakdown=mileage_breakdown,
                notes=mileage.notes,
            )
            mileage.financial_record = record
            mileage.save(update_fields=["financial_record"])

        return Response({
            "mileage": company_mileage_payload(mileage),
            "record": company_record_payload(record),
            "nextUrl": "/tracker/company/records/",
        }, status=status.HTTP_201_CREATED)


class CompanySetupView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request)
        form = CompanyProfileForm(instance=profile)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return Response({
            "profile": company_profile_payload(profile, request) if profile else None,
            "fields": form_schema(form, translations),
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
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return Response({
            "profile": company_profile_payload(profile, request),
            "fields": form_schema(form, translations),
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
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return Response({"profile": company_profile_payload(profile, request), "fields": form_schema(form, translations)})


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
        payload = {
            "profile": company_profile_payload(profile, request),
            "resource": {
                "slug": resource,
                "title": config["title"],
                "singular": config["singular"],
            },
            "items": [company_item_payload(item, config) for item in items],
        }
        if resource == "members":
            invitations = profile.membership_invitations.filter(
                status=CompanyMembershipInvitation.STATUS_PENDING,
            ).select_related("invited_user", "invited_by", "profile").order_by("-created_at")[:100]
            payload["pendingInvitations"] = [company_invitation_payload(invitation) for invitation in invitations]
        return Response(payload)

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
        if isinstance(item, CompanyMembershipInvitation):
            return Response(company_invitation_item_payload(item), status=status.HTTP_201_CREATED)
        return Response(company_item_payload(item, config), status=status.HTTP_201_CREATED)


class CompanyResourceFormView(APIView):
    def get(self, request, resource):
        config = company_resource_config(resource)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        profile = get_user_company_profile(request, config.get("permission"))
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        form = company_form_for_config(config, profile, creating=True, invited_by=request.user)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return Response({
            "profile": company_profile_payload(profile, request),
            "resource": {
                "slug": resource,
                "title": config["title"],
                "singular": config["singular"],
            },
            "fields": form_schema(form, translations),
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
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return Response({
            "profile": company_profile_payload(profile, request),
            "resource": {
                "slug": resource,
                "title": config["title"],
                "singular": config["singular"],
            },
            "item": company_item_payload(item, config),
            "fields": form_schema(form, translations),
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
