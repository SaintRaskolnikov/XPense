import json
import os
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.http import QueryDict
from django.core.paginator import Paginator
from django.db import transaction as db_transaction
from django.db.models import Count, DecimalField, F, IntegerField, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, ExtractMonth, TruncDate
from django.db.utils import OperationalError, ProgrammingError
from django.shortcuts import get_object_or_404
from django.middleware.csrf import get_token
from django.urls import reverse
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.decorators import method_decorator
from django.utils.timezone import localdate, make_aware, now
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from .performance import APIView

from XPense.context_processors import load_translations
from tracker.models import (
    CompanyActivity,
    CompanyBankAccount,
    CompanyBankStatementAllocation,
    CompanyBankStatementLine,
    CompanyCounterparty,
    CompanyCostCenter,
    CompanyDocument,
    CompanyEmployee,
    CompanyExpenseCategoryRule,
    CompanyFinancialRecord,
    CompanyFiscalSettings,
    CompanyInfrastructure,
    CompanyMileageExpense,
    CompanyMembership,
    CompanyMembershipInvitation,
    CompanyPayrollCalculation,
    CompanyProfile,
    CompanyServiceInvoiceItem,
    CompanyTimeEntry,
    CompanySavedView,
    CompanyTaxObligation,
    CompanyVehicle,
    configured_company_service_kind_choices,
    Contribution,
    Goals,
    PersonalInvestment,
    PersonalInvestmentContribution,
    PersonalBankStatementAllocation,
    PersonalBankStatementLine,
    Subscription,
    TeamExpenseAlert,
    TeamSettlement,
    Transaction,
    ProjectMembershipInvitation,
)
from tracker.forms import (
    CompanyBankAccountForm,
    CompanyBankStatementImportForm,
    CompanyCounterpartyForm,
    CompanyCostCenterForm,
    CompanyDocumentForm,
    CompanyEmployeeForm,
    CompanyExpenseCategoryRuleForm,
    CompanyFinancialRecordForm,
    CompanyFiscalSettingsForm,
    CompanyInfrastructureForm,
    CompanyMileageExpenseForm,
    CompanyMembershipInvitationForm,
    CompanyMembershipForm,
    CompanyPayrollCalculatorForm,
    CompanyProfileForm,
    CompanyTaxObligationForm,
    CompanyVehicleForm,
    GoalForm,
    PersonalInvestmentForm,
    SubscriptionForm,
    TransactionForm,
)
from tracker.views import (
    add_months,
    analysis_group_rows,
    allocate_weighted_amount,
    activity_target_url,
    as_money as decimal_money,
    bank_line_abs_amount,
    bank_line_match_candidates,
    match_bank_line_installment,
    bank_statement_fingerprint,
    build_expense_breakdown,
    build_expense_analysis_summary,
    build_mileage_context,
    build_member_relations_for_user,
    build_payroll_calculation,
    build_settlement_plan,
    build_team_debt_snapshot,
    company_month_bounds,
    clamp_day,
    company_access_context,
    critical_company_obligations,
    dismiss_company_obligation_alert,
    company_missing_document_records,
    company_record_worker_map,
    delete_company_instances,
    employee_financial_record_ids,
    create_monthly_mileage_reimbursements,
    execute_company_financial_record,
    create_scheduled_company_record,
    ensure_next_recurring_obligation,
    find_company_counterparty_by_nif,
    get_company_analysis_period,
    get_company_fiscal_settings,
    get_user_company_profile,
    money_text,
    parse_bank_statement_file,
    reverse_company_financial_record_execution,
    model_table_exists,
    normalize_split_mode,
    parse_decimal_input,
    parse_non_negative_number,
    qr_invoice_series,
    qr_payment_method_label,
    settlement_storage_ready,
    selected_excluded_ids,
    selected_query_ids,
    selected_query_values,
    saved_view_querystring,
    sync_company_activities,
)
from tracker.company_qr import infer_vat_rate, infer_vat_treatment, invoice_issued_by_company, parse_portuguese_fiscal_qr
from tracker.company_balance import create_settlement_movement, save_manual_expense, sync_manual_expense_balance
from tracker.company_withholding import sync_qr_withholding
from tracker.company_localization import rule_choice_label
from tracker.category_rules import category_rule_defaults
from tracker.reimbursements import correct_reimbursement, employee_reimbursement_balances, pending_mileage_reimbursements, record_reimbursement, reimbursement_total
from tracker.investments import investment_projection, normalize_rate_schedule
from tracker.fiscal_portugal import (
    calculate_autonomous_tax_breakdown,
    calculate_irc_breakdown,
    calculate_payroll_breakdown,
    calculate_transaction_breakdown,
    company_tax_period_summary,
    fiscal_settings_snapshot,
)
from tracker.payroll_hours import (
    allocate_overtime,
    hourly_days_gross,
    hourly_monthly_gross,
    hourly_rate,
    overtime_rules,
    period_breakdowns,
    preview_entry,
    quote_overtime,
)
from user.forms import ChangePasswordForm, CustomUserCreationForm, EditProfileForm, JoinTeamForm, TeamCreateForm
from user.models import CustomUser, Team
from user.views import get_profile_pictures

from .schemas import HEALTH_EXAMPLE
from .serializers import (
    BootstrapSerializer,
    GoalsPayloadSerializer,
    InvestmentsPayloadSerializer,
    PersonalDashboardSerializer,
    SubscriptionsPayloadSerializer,
)

ZERO = Decimal("0.00")
PAGE_SIZE_CHOICES = {5, 10, 20, 50, 100}


def requested_page_size(raw_value, default=5):
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return default
    return value if value in PAGE_SIZE_CHOICES else default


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


def form_error_payload(form, translations=None):
    errors = {
        field: [error["message"] for error in values]
        for field, values in form.errors.get_json_data().items()
    }
    non_field_errors = errors.pop("__all__", [])
    detail = " ".join(non_field_errors) if non_field_errors else "Please correct the highlighted fields."
    if translations:
        localized_messages = {
            "The entity, account, date and total of a service receipt cannot be changed.": "company_service_receipt_locked_error",
            "The status of a bank-reconciled service receipt cannot be changed.": "company_service_receipt_reconciled_status_error",
        }
        translation_key = localized_messages.get(detail)
        if translation_key:
            detail = translations.get(translation_key, detail)
    return {
        "detail": detail,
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
    pending_project_invitations = 0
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
        pending_project_invitations = ProjectMembershipInvitation.objects.filter(
            invited_user=user,
            status=ProjectMembershipInvitation.STATUS_PENDING,
        ).count()
    except Exception:
        unread_expense_alerts = 0
        pending_settlement_confirmations = 0
        pending_company_invitations = 0
        pending_project_invitations = 0

    return {
        "teamNotificationsUnreadCount": unread_expense_alerts + pending_settlement_confirmations + pending_company_invitations + pending_project_invitations,
        "unreadExpenseAlerts": unread_expense_alerts,
        "pendingSettlementConfirmations": pending_settlement_confirmations,
        "pendingCompanyInvitations": pending_company_invitations,
        "pendingProjectInvitations": pending_project_invitations,
    }


def company_access(request):
    user = request.user
    profile = get_user_company_profile(request)
    if not profile:
        return None
    if profile.owner_id == user.id:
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
        .filter(user=user, profile=profile, is_active=True)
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
    for checkbox_name in ("is_active", "is_completed", "interest_compounds"):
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


def investment_payload(investment):
    projection = investment_projection(investment)
    return {
        "id": investment.id,
        "name": investment.name,
        "investmentType": investment.investment_type,
        "investmentTypeLabel": investment.get_investment_type_display(),
        "entity": investment.entity,
        "accountReference": investment.account_reference or "",
        "initialAmount": money(investment.initial_amount),
        "currentValue": money(investment.current_value),
        "startDate": date_value(investment.start_date),
        "endDate": date_value(investment.end_date),
        "annualInterestRate": decimal_string(investment.annual_interest_rate, "0.0001"),
        "rateMode": investment.rate_mode,
        "rateModeLabel": investment.get_rate_mode_display(),
        "rateSchedule": normalize_rate_schedule(investment.rate_schedule),
        "rateVariationNote": investment.rate_variation_note or "",
        "interestCompounds": investment.interest_compounds,
        "compoundingFrequency": investment.compounding_frequency,
        "compoundingFrequencyLabel": investment.get_compounding_frequency_display(),
        "annualFeeRate": decimal_string(investment.annual_fee_rate, "0.0001"),
        "estimatedTaxRate": decimal_string(investment.estimated_tax_rate, "0.0001"),
        "status": investment.status,
        "statusLabel": investment.get_status_display(),
        "notes": investment.notes or "",
        "contributions": [{
            "id": item.pk,
            "amount": money(item.amount),
            "date": date_value(item.contribution_date),
        } for item in investment.contributions.all()],
        "projection": projection,
        "createdAt": datetime_value(investment.created_at),
        "updatedAt": datetime_value(investment.updated_at),
    }


def investment_choices_payload():
    return {
        "investmentTypeChoices": choice_payload(PersonalInvestment.INVESTMENT_TYPE_CHOICES),
        "rateModeChoices": choice_payload(PersonalInvestment.RATE_MODE_CHOICES),
        "compoundingFrequencyChoices": choice_payload(PersonalInvestment.COMPOUNDING_FREQUENCY_CHOICES),
        "statusChoices": choice_payload(PersonalInvestment.STATUS_CHOICES),
    }


def investments_payload(user, page_number=1, page_size=5):
    investments = PersonalInvestment.objects.filter(user=user).order_by("-created_at", "-pk")
    page = Paginator(investments, page_size).get_page(page_number)
    page_investments = list(page.object_list.prefetch_related("contributions"))
    rows = [investment_payload(investment) for investment in page_investments]
    totals = investments.aggregate(
        initial_total=Sum("initial_amount"),
        current_total=Sum("current_value"),
        active_total=Count("pk", filter=Q(status="active")),
    )
    initial_total = totals["initial_total"] or ZERO
    current_total = totals["current_total"] or ZERO
    projection_investments = investments.only(
        "start_date", "end_date", "current_value", "annual_interest_rate", "annual_fee_rate",
        "estimated_tax_rate", "interest_compounds", "compounding_frequency", "rate_mode", "rate_schedule",
    ).iterator(chunk_size=100)
    projected_total = ZERO
    net_interest_total = ZERO
    for investment in projection_investments:
        projection = investment_projection(investment)
        projected_total += Decimal(projection["projectedValue"])
        net_interest_total += Decimal(projection["netInterest"])
    return {
        "investments": rows,
        "pagination": company_list_pagination_payload(page, page_size),
        "summary": {
            "totalInvestments": page.paginator.count,
            "activeInvestments": totals["active_total"],
            "totalInitialAmount": money(initial_total),
            "totalCurrentValue": money(current_total),
            "totalGain": money(current_total - initial_total),
            "totalProjectedValue": money(projected_total),
            "totalNetInterest": money(net_interest_total),
        },
        **investment_choices_payload(),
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
    prefetched_members = getattr(team, "ordered_members", None)
    payload = {
        "id": team.id,
        "teamCode": team.team_code,
        "name": team.name,
        "description": team.description or "",
        "pictureUrl": team_picture_url(team),
        "creator": simple_user_payload(team.creator),
        "membersCount": len(prefetched_members) if prefetched_members is not None else (
            team.member_count if hasattr(team, "member_count") else team.users.count()
        ),
        "detailUrl": reverse("tracker:team_details", args=[team.team_code]),
    }
    if include_members:
        payload["members"] = [
            simple_user_payload(member)
            for member in (prefetched_members if prefetched_members is not None else team.users.all().order_by("username"))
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
        "projectId": transaction.project_id,
        "projectName": str(transaction.project.name) if transaction.project else "",
        "editUrl": reverse("tracker:edit_transaction", args=[transaction.transaction_hash]),
        "deleteUrl": reverse("tracker:delete_transaction", args=[transaction.transaction_hash]),
    }


def transaction_options_payload(user):
    return {
        "categoryChoices": category_choice_payload(getattr(user, "language", "en")),
        "transactionTypeChoices": choice_payload(Transaction.TRANSACTION_TYPES),
        "teams": [
            team_payload(team)
            for team in Team.objects.filter(pk__in=Team.objects.filter(users=user).values("pk")).select_related("creator").annotate(
                member_count=Count("users", distinct=True)
            ).order_by("name")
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
    pending_project_invitations_count = 0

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

    project_invitation_items = []
    try:
        project_invitation_qs = (
            ProjectMembershipInvitation.objects
            .filter(invited_user=request.user)
            .select_related("project", "invited_by", "invited_user")
            .order_by("-created_at")
        )
        pending_project_invitations_count = project_invitation_qs.filter(
            status=ProjectMembershipInvitation.STATUS_PENDING,
        ).count()
        if active_filter == "unread":
            project_invitation_qs = project_invitation_qs.filter(status=ProjectMembershipInvitation.STATUS_PENDING)
        project_invitation_items = list(project_invitation_qs[:120])
    except (ProgrammingError, OperationalError):
        project_invitation_items = []
        pending_project_invitations_count = 0

    if active_filter in {"all", "unread", "invitations"}:
        for invitation in project_invitation_items:
            is_pending = invitation.status == ProjectMembershipInvitation.STATUS_PENDING
            feed_items.append({
                "kind": "project-invitation",
                "id": invitation.id,
                "createdAt": datetime_value(invitation.created_at),
                "isUnread": is_pending,
                "projectId": invitation.project_id,
                "projectName": str(invitation.project.name or ""),
                "invitedByUsername": invitation.invited_by.username if invitation.invited_by else "",
                "roleLabel": invitation.get_role_display(),
                "status": invitation.status,
                "canRespond": is_pending,
                "deepLink": f"/tracker/projects/{invitation.project_id}/",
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
        "pendingProjectInvitationsCount": pending_project_invitations_count,
        "unreadTotalCount": unread_expense_count + pending_settlement_confirmations_count + pending_company_invitations_count + pending_project_invitations_count,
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
        "title_key": "company_bank_accounts_title",
        "singular": "Bank account",
        "singular_key": "company_bank_account",
        "model": CompanyBankAccount,
        "form": CompanyBankAccountForm,
        "permission": "can_manage_records",
        "search": ("label", "bank_name", "iban", "notes"),
        "amount": "current_balance",
    },
    "counterparties": {
        "title": "Counterparties",
        "title_key": "company_counterparties_title",
        "singular": "Counterparty",
        "singular_key": "company_counterparty",
        "model": CompanyCounterparty,
        "form": CompanyCounterpartyForm,
        "permission": "can_manage_records",
        "search": ("name", "nif", "contact", "email", "address"),
    },
    "employees": {
        "title": "Employees",
        "title_key": "company_employees_title",
        "singular": "Employee",
        "singular_key": "company_employee",
        "model": CompanyEmployee,
        "form": CompanyEmployeeForm,
        "permission": "can_manage_payroll",
        "search": ("name", "nif", "niss", "contract_type", "notes"),
        "amount": "default_gross_salary",
    },
    "documents": {
        "title": "Documents",
        "title_key": "company_documents_title",
        "singular": "Document",
        "singular_key": "company_document",
        "model": CompanyDocument,
        "form": CompanyDocumentForm,
        "permission": "can_manage_documents",
        "profile_form": True,
        "search": ("title", "category", "invoice_number", "extracted_supplier_nif", "notes"),
        "amount": "extracted_total",
    },
    "vehicles": {
        "title": "Vehicles",
        "title_key": "company_vehicles_title",
        "singular": "Vehicle",
        "singular_key": "company_vehicle",
        "model": CompanyVehicle,
        "form": CompanyVehicleForm,
        "permission": "can_manage_payroll",
        "search": ("label", "plate", "ownership", "notes"),
    },
    "infrastructures": {
        "title": "Infrastructure",
        "title_key": "company_infrastructures_title",
        "singular": "Infrastructure",
        "singular_key": "company_infrastructure",
        "model": CompanyInfrastructure,
        "form": CompanyInfrastructureForm,
        "permission": "can_manage_records",
        "search": ("label", "kind", "location", "reference", "notes"),
        "amount": "monthly_cost",
    },
    "expense-rules": {
        "title": "Expense rules",
        "title_key": "company_expense_rules_title",
        "singular": "Expense rule",
        "singular_key": "company_expense_rule",
        "model": CompanyExpenseCategoryRule,
        "form": CompanyExpenseCategoryRuleForm,
        "permission": "can_manage_records",
        "profile_form": True,
        "search": ("name", "reference_code", "default_cost_center", "notes"),
        "amount": "default_amount",
    },
    "cost-centers": {
        "title": "Cost centers",
        "title_key": "company_cost_centers_title",
        "singular": "Cost center",
        "singular_key": "company_cost_center",
        "model": CompanyCostCenter,
        "form": CompanyCostCenterForm,
        "permission": "can_manage_records",
        "profile_form": True,
        "search": ("name",),
    },
    "records": {
        "title": "Records",
        "title_key": "company_records_title",
        "singular": "Record",
        "singular_key": "company_record",
        "model": CompanyFinancialRecord,
        "form": CompanyFinancialRecordForm,
        "permission": "can_manage_records",
        "profile_form": True,
        "search": ("description", "category", "cost_center", "invoice_number", "notes"),
        "amount": "total_amount",
    },
    "obligations": {
        "title": "Tax obligations",
        "title_key": "company_tax_obligations",
        "singular": "Tax obligation",
        "singular_key": "company_tax_obligation",
        "model": CompanyTaxObligation,
        "form": CompanyTaxObligationForm,
        "permission": "can_manage_records",
        "profile_form": True,
        "search": ("title", "obligation_type", "responsible", "notes"),
        "amount": "estimated_amount",
    },
    "members": {
        "title": "Company users",
        "title_key": "company_members_title",
        "singular": "Company user",
        "singular_key": "company_member",
        "model": CompanyMembership,
        "form": CompanyMembershipForm,
        "create_form": CompanyMembershipInvitationForm,
        "permission": "can_manage_members",
        "profile_form": True,
        "search": ("access_role", "notes"),
    },
}


def serialized_value(value):
    if callable(value):
        value = value()
    if value is None:
        return ""
    if isinstance(value, bool):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, indent=2, ensure_ascii=False)
    if isinstance(value, Decimal):
        return money(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "pk"):
        return str(value.pk)
    return str(value)


def serialized_form_value(field, value):
    if callable(value):
        value = value()
    if isinstance(field.widget, forms.DateInput):
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
    return serialized_value(value)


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
    if isinstance(field, forms.URLField):
        return "url"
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
    ("CompanyMileageExpenseForm", "employee"): "company_mileage_employee_help",
    ("CompanyMileageExpenseForm", "vehicle"): "company_mileage_vehicle_help",
    ("CompanyMileageExpenseForm", "trip_date"): "company_mileage_trip_date_help",
    ("CompanyMileageExpenseForm", "origin"): "company_mileage_origin_help",
    ("CompanyMileageExpenseForm", "destination"): "company_mileage_destination_help",
    ("CompanyMileageExpenseForm", "purpose"): "company_mileage_purpose_help",
    ("CompanyMileageExpenseForm", "notes"): "company_mileage_notes_help",
    ("CompanyFinancialRecordForm", "payer_employee"): "company_employee_payer_help",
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
    "irc_startup_reduced_rate": "company_fiscal_irc_startup_help",
    "irc_sme_threshold": "company_fiscal_irc_threshold_help",
    "municipal_surcharge_rate": "company_fiscal_municipal_surcharge_help",
    "vat_rate_options": "company_fiscal_vat_options_help",
    "withholding_rate_options": "company_fiscal_withholding_options_help",
    "service_kind_options": "company_fiscal_service_kind_options_help",
    "state_surcharge_brackets": "company_fiscal_state_surcharge_help",
    "autonomous_taxation_rates": "company_fiscal_autonomous_rates_help",
    "stamp_duty_rates": "company_fiscal_stamp_duty_help",
    "transaction_tax_defaults": "company_fiscal_transaction_defaults_help",
    "tax_deadline_rules": "company_fiscal_deadline_rules_help",
    "tax_payment_entities": "company_fiscal_payment_entities_help",
    "overtime_rules": "company_fiscal_overtime_rules_help",
    "pay_basis": "company_employee_pay_basis_help",
    "contractual_monthly_hours": "company_employee_monthly_hours_help",
    "hourly_rate_override": "company_employee_hourly_rate_help",
    "payment_entity": "company_fiscal_payment_entity_help",
    "responsible_party": "company_fiscal_responsible_party_help",
    "calculation_basis": "company_fiscal_calculation_basis_help",
    "legal_reference": "company_fiscal_legal_reference_help",
    "project": "company_project_field_help",
}


def form_schema(form, translations=None):
    translations = translations or {}
    fields = []
    for name, field in form.fields.items():
        if isinstance(field.widget, forms.HiddenInput):
            continue
        value = form.get_initial_for_field(field, name)
        instance = getattr(form, "instance", None)
        if instance and getattr(instance, "pk", None):
            raw_value = getattr(instance, name, value)
            if isinstance(field, forms.ModelMultipleChoiceField):
                value = [str(item.pk) for item in raw_value.all()]
            else:
                value = serialized_form_value(field, raw_value)
        else:
            value = serialized_form_value(field, value)
        label = translations.get(f"company_field_{name}", str(field.label or name.replace("_", " ").title()))
        help_text = str(field.help_text or "")
        help_key = COMPANY_FIELD_HELP_KEYS.get((form.__class__.__name__, name)) or COMPANY_FIELD_HELP_KEYS.get(name)
        if help_key:
            help_text = translations.get(help_key, help_text)
        choices = field_choices(field)
        if form.__class__.__name__ in {"CompanyMembershipForm", "CompanyMembershipInvitationForm"} and name == "access_role":
            for choice in choices:
                choice["label"] = translations.get(f"company_access_role_{choice['code']}", choice["label"])
                if choice["code"] in CompanyMembership.ROLE_PERMISSION_DEFAULTS:
                    choice["defaults"] = {
                        key: "true" if value else "false"
                        for key, value in CompanyMembership.permission_defaults_for_role(choice["code"]).items()
                    }
        if form.__class__.__name__ == "CompanyFinancialRecordForm" and name == "category_rule":
            rules = {str(rule.pk): rule for rule in field.queryset.select_related("default_project", "default_counterparty")}
            for choice in choices:
                rule = rules.get(choice["code"])
                if rule:
                    choice["defaults"] = category_rule_defaults(rule)
        if form.__class__.__name__ == "CompanyExpenseCategoryRuleForm" and name in {"default_service_kind", "default_vat_treatment"}:
            for choice in choices:
                choice["label"] = rule_choice_label(name, choice["code"], choice["label"], translations)
        fields.append({
            "name": name,
            "label": label,
            "type": field_type(field),
            "required": field.required,
            "value": value,
            "choices": choices,
            "helpText": help_text,
        })
    return fields


def company_profile_payload(profile, request, access=None):
    if access is None:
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


def company_resource_meta(resource, config, translations=None):
    translations = translations or {}
    return {
        "slug": resource,
        "title": translations.get(config.get("title_key", ""), config["title"]),
        "singular": translations.get(config.get("singular_key", ""), config["singular"]),
    }


def company_resource_queryset(profile, config):
    model = config["model"]
    if model is CompanyMembership:
        return profile.memberships.select_related("user", "employee")
    if model is CompanyFinancialRecord:
        return model.objects.filter(profile=profile).select_related("payer_employee", "bank_account", "counterparty", "document")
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


def list_choice_payload(choices):
    return [
        {"code": str(value), "label": str(label)}
        for value, label in choices
    ]


def company_choice_values(choices):
    return {str(value) for value, _label in choices}


def dynamic_choice_payload(values):
    return [
        {"code": str(value), "label": str(value)}
        for value in values
        if value
    ]


def filter_field_payload(name, label, selected, empty_label, options, field_type="select"):
    return {
        "name": name,
        "label": label,
        "selected": str(selected or ""),
        "emptyLabel": empty_label,
        "options": options,
        "type": field_type,
    }


def bulk_field_payload(name, label, empty_label, options):
    return {
        "name": name,
        "label": label,
        "emptyLabel": empty_label,
        "options": options,
    }


def company_list_query_matches(query, *values):
    if not query:
        return True
    needle = str(query).casefold()
    return any(needle in str(value or "").casefold() for value in values)


def company_list_pagination_payload(page, page_size):
    return {
        "page": page.number,
        "pageSize": page_size,
        "numPages": page.paginator.num_pages,
        "total": page.paginator.count,
        "hasNext": page.has_next(),
        "hasPrevious": page.has_previous(),
        "nextPage": page.next_page_number() if page.has_next() else None,
        "previousPage": page.previous_page_number() if page.has_previous() else None,
    }


def company_record_list_payload(record):
    return {
        **company_item_payload(record, COMPANY_RESOURCE_CONFIG["records"]),
        "isSettlementMovement": bool(record.settlement_parent_id),
        "amount": (
            money(record.settlement_remaining) if record.settlement_remaining is not None
            else "" if record.payment_status == "partial" else money(record.total_amount)
        ),
        "subtitle": " · ".join(filter(None, [
            record.get_record_type_display(),
            record.category,
            date_value(record.issue_date),
            record.counterparty.name if record.counterparty else record.counterparty_tax_id,
        ])),
        "chips": [
            record.get_payment_status_display(), record.get_accounting_status_display(),
            *([str(record.payer_employee.name)] if record.payer_employee_id else []),
            *([str(record.bank_account.label)] if record.bank_account_id else []),
        ],
        "amountTone": "positive" if record.record_type == "income" or record.calculation_source == "employee_reimbursement_correction" else "negative",
    }


def company_record_summary_payload(records):
    records = records.exclude(calculation_source__in=["employee_reimbursement", "employee_reimbursement_correction"])
    unknown_count = records.filter(payment_status="partial", settlement_remaining__isnull=True).count()
    records = records.exclude(payment_status="partial", settlement_remaining__isnull=True)
    records = records.annotate(display_amount=Coalesce("settlement_remaining", "total_amount"))
    totals = records.aggregate(
        incoming=coalesced_sum("display_amount", filter=Q(record_type="income")),
        outgoing=coalesced_sum("display_amount", filter=~Q(record_type="income")),
    )
    incoming = totals["incoming"]
    outgoing = totals["outgoing"]
    return {
        "total": money(incoming + outgoing),
        "incoming": money(incoming),
        "outgoing": money(outgoing),
        "net": money(incoming - outgoing),
        "unknownCount": unknown_count,
    }


def company_document_list_payload(document):
    tags = list(document.tags.all())
    return {
        **company_item_payload(document, COMPANY_RESOURCE_CONFIG["documents"]),
        "subtitle": " · ".join(filter(None, [
            document.get_document_type_display(),
            document.get_workspace_display(),
            document.category,
            date_value(document.issue_date),
            document.counterparty.name if document.counterparty else "",
            ", ".join(tag.name for tag in tags),
        ])),
        "chips": [document.get_status_display(), document.get_accounting_status_display()],
    }


def company_employee_list_payload(employee, translations):
    return {
        **company_item_payload(employee, COMPANY_RESOURCE_CONFIG["employees"]),
        "subtitle": " · ".join(filter(None, [
            employee.get_role_display(),
            employee.contract_type,
            employee.user.username if employee.user else "",
            f"{translations['company_nif']} {employee.nif}" if employee.nif else "",
        ])),
        "chips": [translations["company_active"] if employee.is_active else translations["company_inactive"]],
    }


def company_vehicle_list_payload(vehicle, translations):
    payload = company_item_payload(vehicle, COMPANY_RESOURCE_CONFIG["vehicles"])
    payload["amount"] = f"{decimal_string(vehicle.default_rate_per_km, '0.0001')} €/km" if vehicle.default_rate_per_km is not None else ""
    payload["subtitle"] = " · ".join(filter(None, [vehicle.get_ownership_display(), vehicle.plate]))
    payload["chips"] = [translations["company_active"] if vehicle.is_active else translations["company_inactive"]]
    return payload


def company_infrastructure_list_payload(infrastructure, translations):
    return {
        **company_item_payload(infrastructure, COMPANY_RESOURCE_CONFIG["infrastructures"]),
        "subtitle": " · ".join(filter(None, [
            infrastructure.get_kind_display(),
            infrastructure.location,
            infrastructure.reference,
        ])),
        "chips": [translations["company_active"] if infrastructure.is_active else translations["company_inactive"]],
    }


def company_bank_account_list_payload(account, translations):
    return {
        **company_item_payload(account, COMPANY_RESOURCE_CONFIG["bank-accounts"]),
        "subtitle": account.bank_name or translations["company_no_bank"],
        "chips": [
            translations["company_primary_account"] if account.is_default else translations["company_not_primary_account"],
        ],
    }


def company_counterparty_list_payload(counterparty, translations):
    return {
        **company_item_payload(counterparty, COMPANY_RESOURCE_CONFIG["counterparties"]),
        "subtitle": " · ".join(filter(None, [
            counterparty.get_kind_display(),
            f"{translations['company_nif']} {counterparty.nif}" if counterparty.nif else "",
            counterparty.contact,
        ])),
        "chips": [counterparty.get_kind_display()],
    }


def company_generic_list_payload(item, config):
    payload = company_item_payload(item, config)
    payload["chips"] = []
    payload["amountTone"] = "neutral"
    return payload


def company_obligation_list_payload(obligation):
    payload = company_item_payload(obligation, COMPANY_RESOURCE_CONFIG["obligations"])
    payload["amount"] = money(fiscal_obligation_amount(obligation))
    payload["amountTone"] = "negative"
    payload["subtitle"] = " · ".join(filter(None, [
        obligation.get_obligation_type_display(),
        obligation.payment_entity,
        date_value(obligation.due_date),
    ]))
    payload["chips"] = [obligation.get_status_display()]
    return payload


def paginated_list_payload(items, request, mapper, default_page_size=5):
    page_size = requested_page_size(request.query_params.get("page_size"), default_page_size)
    page = Paginator(items, page_size).get_page(request.query_params.get("page", 1))
    return [mapper(item) for item in page], company_list_pagination_payload(page, page_size)


def company_resource_list_payload(request, profile, resource, config, translations):
    query = (request.query_params.get("q") or "").strip()
    filters = []
    bulk_fields = []
    can_bulk_delete = resource != "members"
    empty_message = translations.get("company_no_items_found", "No items found.")
    summary = None

    if resource == "records":
        record_type = request.query_params.get("record_type") or ""
        payment_status = request.query_params.get("payment_status") or ""
        accounting_status = request.query_params.get("accounting_status") or ""
        category = request.query_params.get("category") or ""
        cost_center = request.query_params.get("cost_center") or ""
        service_kind = request.query_params.get("service_kind") or ""
        records = (
            profile.financial_records
            .filter(Q(project__isnull=True) | Q(project__show_in_main_movements=True))
            .select_related("counterparty", "bank_account", "document", "project", "payer_employee")
            .order_by("-issue_date", "-created_at")
        )
        if query:
            records = records.filter(
                Q(description__icontains=query)
                | Q(category__icontains=query)
                | Q(counterparty__name__icontains=query)
                | Q(invoice_number__icontains=query)
            )
        if record_type:
            records = records.filter(record_type=record_type)
        if payment_status:
            records = records.filter(payment_status=payment_status)
        if accounting_status:
            records = records.filter(accounting_status=accounting_status)
        if category:
            records = records.filter(category=category)
        if cost_center:
            records = records.filter(cost_center=cost_center)
        if service_kind:
            records = records.filter(service_kind=service_kind)
        all_records = profile.financial_records.filter(Q(project__isnull=True) | Q(project__show_in_main_movements=True))
        service_kind_choices = configured_company_service_kind_choices(
            get_company_fiscal_settings(profile).service_kind_options,
        )
        filters = [
            filter_field_payload("record_type", translations["company_field_record_type"], record_type, translations["company_all_types"], list_choice_payload(CompanyFinancialRecord.RECORD_TYPE_CHOICES)),
            filter_field_payload("payment_status", translations["company_field_payment_status"], payment_status, translations["company_all_payment_statuses"], list_choice_payload(CompanyFinancialRecord.PAYMENT_STATUS_CHOICES)),
            filter_field_payload("accounting_status", translations["company_field_accounting_status"], accounting_status, translations["company_all_accounting_statuses"], list_choice_payload(CompanyFinancialRecord.ACCOUNTING_STATUS_CHOICES)),
            filter_field_payload("category", translations["company_field_category"], category, translations["company_all_categories"], dynamic_choice_payload(all_records.exclude(category="").values_list("category", flat=True).distinct().order_by("category"))),
            filter_field_payload("cost_center", translations["company_field_cost_center"], cost_center, translations["company_all_cost_centers"], dynamic_choice_payload(all_records.exclude(cost_center="").values_list("cost_center", flat=True).distinct().order_by("cost_center"))),
            filter_field_payload("service_kind", translations["company_field_service_kind"], service_kind, translations["company_all_service_kinds"], list_choice_payload(service_kind_choices)),
        ]
        bulk_fields = [
            bulk_field_payload("bulk_payment_status", translations["company_bulk_payment_status"], translations["company_keep_payment_status"], list_choice_payload(CompanyFinancialRecord.PAYMENT_STATUS_CHOICES)),
            bulk_field_payload("bulk_accounting_status", translations["company_bulk_accounting_status"], translations["company_keep_accounting_status"], list_choice_payload(CompanyFinancialRecord.ACCOUNTING_STATUS_CHOICES)),
        ]
        items, pagination = paginated_list_payload(records, request, company_record_list_payload, default_page_size=5)
        summary = company_record_summary_payload(records)
        empty_message = translations["company_no_filtered_records"]
    elif resource == "documents":
        document_type = request.query_params.get("document_type") or ""
        document_status = request.query_params.get("status") or ""
        accounting_status = request.query_params.get("accounting_status") or ""
        workspace = request.query_params.get("workspace") or ""
        tag_id = request.query_params.get("tag") or ""
        counterparty_id = request.query_params.get("counterparty") or ""
        period_start_raw = request.query_params.get("period_start") or ""
        period_end_raw = request.query_params.get("period_end") or ""
        period_start = parse_date(period_start_raw)
        period_end = parse_date(period_end_raw)
        documents = profile.documents.select_related("counterparty", "uploaded_by").prefetch_related("tags").order_by("-issue_date", "-created_at")
        if document_type:
            documents = documents.filter(document_type=document_type)
        if document_status:
            documents = documents.filter(status=document_status)
        if accounting_status:
            documents = documents.filter(accounting_status=accounting_status)
        if workspace:
            documents = documents.filter(workspace=workspace)
        if str(tag_id).isdigit():
            documents = documents.filter(tags__id=int(tag_id))
        if str(counterparty_id).isdigit():
            documents = documents.filter(counterparty_id=int(counterparty_id))
        if period_start:
            documents = documents.filter(issue_date__gte=period_start)
        if period_end:
            documents = documents.filter(issue_date__lte=period_end)
        document_items = [
            document for document in documents
            if company_list_query_matches(
                query,
                document.title,
                document.category,
                document.invoice_number,
                document.extracted_supplier_nif,
                document.counterparty.name if document.counterparty else "",
                " ".join(tag.name for tag in document.tags.all()),
            )
        ] if query else documents
        filters = [
            filter_field_payload("document_type", translations["company_field_document_type"], document_type, translations["company_all_document_types"], list_choice_payload(CompanyDocument.DOCUMENT_TYPE_CHOICES)),
            filter_field_payload("status", translations["company_field_status"], document_status, translations["company_all_document_statuses"], list_choice_payload(CompanyDocument.STATUS_CHOICES)),
            filter_field_payload("accounting_status", translations["company_field_accounting_status"], accounting_status, translations["company_all_accounting_statuses"], list_choice_payload(CompanyDocument.ACCOUNTING_STATUS_CHOICES)),
            filter_field_payload("workspace", translations.get("company_field_workspace", "Workspace"), workspace, translations.get("company_all_workspaces", "All workspaces"), list_choice_payload(CompanyDocument.WORKSPACE_CHOICES)),
            filter_field_payload("tag", translations.get("company_field_tags", "Tags"), tag_id, translations.get("company_all_tags", "All tags"), [{"code": str(tag.pk), "label": tag.name} for tag in profile.document_tags.all()]),
            filter_field_payload("counterparty", translations["company_field_counterparty"], counterparty_id, translations.get("company_all_counterparties", "All counterparties"), [{"code": str(counterparty.pk), "label": counterparty.name} for counterparty in profile.counterparties.all()]),
            filter_field_payload("period_start", translations["company_field_start_date"], period_start_raw, "", [], "date"),
            filter_field_payload("period_end", translations["company_field_end_date"], period_end_raw, "", [], "date"),
        ]
        bulk_fields = [
            bulk_field_payload("bulk_document_type", translations["company_bulk_document_type"], translations["company_keep_document_type"], list_choice_payload(CompanyDocument.DOCUMENT_TYPE_CHOICES)),
            bulk_field_payload("bulk_status", translations["company_field_status"], translations["company_keep_document_status"], list_choice_payload(CompanyDocument.STATUS_CHOICES)),
            bulk_field_payload("bulk_accounting_status", translations["company_bulk_accounting_status"], translations["company_keep_accounting_status"], list_choice_payload(CompanyDocument.ACCOUNTING_STATUS_CHOICES)),
            bulk_field_payload("bulk_workspace", translations.get("company_field_workspace", "Workspace"), translations.get("company_keep_workspace", "Keep workspace"), list_choice_payload(CompanyDocument.WORKSPACE_CHOICES)),
            bulk_field_payload("bulk_tag", translations.get("company_field_tags", "Tags"), translations.get("company_add_tag_to_selection", "Add tag"), [{"code": str(tag.pk), "label": tag.name} for tag in profile.document_tags.all()]),
        ]
        items, pagination = paginated_list_payload(document_items, request, company_document_list_payload, default_page_size=5)
        empty_message = translations["company_no_filtered_documents"]
    elif resource == "employees":
        role = request.query_params.get("role") or ""
        active_status = request.query_params.get("active_status") or ""
        employees = profile.employees.select_related("user").order_by("-is_active", "name")
        if role:
            employees = employees.filter(role=role)
        if active_status == "active":
            employees = employees.filter(is_active=True)
        elif active_status == "inactive":
            employees = employees.filter(is_active=False)
        employee_items = [
            employee for employee in employees
            if company_list_query_matches(
                query,
                employee.name,
                employee.nif,
                employee.niss,
                employee.contract_type,
                employee.user.username if employee.user else "",
                employee.user.email if employee.user else "",
            )
        ] if query else employees
        filters = [
            filter_field_payload("role", translations["company_field_role"], role, translations["company_all_roles"], list_choice_payload(CompanyEmployee.ROLE_CHOICES)),
            filter_field_payload("active_status", translations["company_active_status"], active_status, translations["company_all_activity_statuses"], [
                {"code": "active", "label": translations["company_active"]},
                {"code": "inactive", "label": translations["company_inactive"]},
            ]),
        ]
        bulk_fields = [
            bulk_field_payload("bulk_role", translations["company_bulk_role"], translations["company_keep_role"], list_choice_payload(CompanyEmployee.ROLE_CHOICES)),
            bulk_field_payload("bulk_is_active", translations["company_bulk_active_state"], translations["company_keep_active_state"], [
                {"code": "true", "label": translations["company_active"]},
                {"code": "false", "label": translations["company_inactive"]},
            ]),
        ]
        items, pagination = paginated_list_payload(employee_items, request, lambda employee: company_employee_list_payload(employee, translations))
        empty_message = translations["company_no_filtered_employees"]
    elif resource == "vehicles":
        ownership = request.query_params.get("ownership") or ""
        active_status = request.query_params.get("active_status") or ""
        vehicles = profile.vehicles.all().order_by("-is_active", "label")
        if ownership:
            vehicles = vehicles.filter(ownership=ownership)
        if active_status == "active":
            vehicles = vehicles.filter(is_active=True)
        elif active_status == "inactive":
            vehicles = vehicles.filter(is_active=False)
        vehicle_items = [
            vehicle for vehicle in vehicles
            if company_list_query_matches(query, vehicle.label, vehicle.plate, vehicle.notes)
        ] if query else vehicles
        filters = [
            filter_field_payload("ownership", translations["company_field_ownership"], ownership, translations["company_all_ownerships"], list_choice_payload(CompanyVehicle.OWNERSHIP_CHOICES)),
            filter_field_payload("active_status", translations["company_active_status"], active_status, translations["company_all_activity_statuses"], [
                {"code": "active", "label": translations["company_active"]},
                {"code": "inactive", "label": translations["company_inactive"]},
            ]),
        ]
        bulk_fields = [
            bulk_field_payload("bulk_ownership", translations["company_bulk_ownership"], translations["company_keep_ownership"], list_choice_payload(CompanyVehicle.OWNERSHIP_CHOICES)),
            bulk_field_payload("bulk_is_active", translations["company_bulk_active_state"], translations["company_keep_active_state"], [
                {"code": "true", "label": translations["company_active"]},
                {"code": "false", "label": translations["company_inactive"]},
            ]),
        ]
        items, pagination = paginated_list_payload(vehicle_items, request, lambda vehicle: company_vehicle_list_payload(vehicle, translations))
        empty_message = translations["company_no_filtered_vehicles"]
    elif resource == "infrastructures":
        kind = request.query_params.get("kind") or ""
        active_status = request.query_params.get("active_status") or ""
        infrastructures = profile.infrastructures.all().order_by("-is_active", "label")
        if kind:
            infrastructures = infrastructures.filter(kind=kind)
        if active_status == "active":
            infrastructures = infrastructures.filter(is_active=True)
        elif active_status == "inactive":
            infrastructures = infrastructures.filter(is_active=False)
        infrastructure_items = [
            infrastructure for infrastructure in infrastructures
            if company_list_query_matches(
                query,
                infrastructure.label,
                infrastructure.kind,
                infrastructure.location,
                infrastructure.reference,
                infrastructure.notes,
            )
        ] if query else infrastructures
        filters = [
            filter_field_payload("kind", translations["company_field_kind"], kind, translations["company_all_infrastructure_kinds"], list_choice_payload(CompanyInfrastructure.KIND_CHOICES)),
            filter_field_payload("active_status", translations["company_active_status"], active_status, translations["company_all_activity_statuses"], [
                {"code": "active", "label": translations["company_active"]},
                {"code": "inactive", "label": translations["company_inactive"]},
            ]),
        ]
        bulk_fields = [
            bulk_field_payload("bulk_kind", translations["company_bulk_infrastructure_kind"], translations["company_keep_infrastructure_kind"], list_choice_payload(CompanyInfrastructure.KIND_CHOICES)),
            bulk_field_payload("bulk_is_active", translations["company_bulk_active_state"], translations["company_keep_active_state"], [
                {"code": "true", "label": translations["company_active"]},
                {"code": "false", "label": translations["company_inactive"]},
            ]),
        ]
        items, pagination = paginated_list_payload(infrastructure_items, request, lambda item: company_infrastructure_list_payload(item, translations))
        empty_message = translations["company_no_filtered_infrastructures"]
    elif resource == "bank-accounts":
        default_status = request.query_params.get("default_status") or ""
        accounts = profile.bank_accounts.all().order_by("-is_default", "label")
        if default_status == "default":
            accounts = accounts.filter(is_default=True)
        elif default_status == "not_default":
            accounts = accounts.filter(is_default=False)
        account_items = [
            account for account in accounts
            if company_list_query_matches(query, account.label, account.bank_name, account.iban)
        ] if query else accounts
        filters = [
            filter_field_payload("default_status", translations["company_primary"], default_status, translations["company_all_primary_statuses"], [
                {"code": "default", "label": translations["company_primary_account"]},
                {"code": "not_default", "label": translations["company_not_primary_account"]},
            ]),
        ]
        bulk_fields = [
            bulk_field_payload("bulk_is_default", translations["company_bulk_primary_account"], translations["company_keep_primary_status"], [
                {"code": "default", "label": translations["company_mark_primary_account"]},
                {"code": "not_default", "label": translations["company_remove_primary_account"]},
            ]),
        ]
        items, pagination = paginated_list_payload(account_items, request, lambda account: company_bank_account_list_payload(account, translations))
        empty_message = translations["company_no_filtered_bank_accounts"]
    elif resource == "counterparties":
        kind = request.query_params.get("kind") or ""
        counterparties = profile.counterparties.all().order_by("name")
        if kind:
            counterparties = counterparties.filter(kind=kind)
        counterparty_items = [
            counterparty for counterparty in counterparties
            if company_list_query_matches(query, counterparty.name, counterparty.nif, counterparty.contact, counterparty.email, counterparty.address)
        ] if query else counterparties
        filters = [
            filter_field_payload("kind", translations["company_field_kind"], kind, translations["company_all_counterparty_kinds"], list_choice_payload(CompanyCounterparty.KIND_CHOICES)),
        ]
        bulk_fields = [
            bulk_field_payload("bulk_kind", translations["company_bulk_counterparty_kind"], translations["company_keep_counterparty_kind"], list_choice_payload(CompanyCounterparty.KIND_CHOICES)),
        ]
        items, pagination = paginated_list_payload(counterparty_items, request, lambda counterparty: company_counterparty_list_payload(counterparty, translations))
        empty_message = translations["company_no_filtered_counterparties"]
    elif resource == "obligations":
        settings_obj = get_company_fiscal_settings(profile)
        sync_company_fiscal_obligations(profile, settings_obj)
        obligation_type = request.query_params.get("obligation_type") or ""
        obligation_status = request.query_params.get("status") or ""
        payment_entity = request.query_params.get("payment_entity") or ""
        obligations = profile.tax_obligations.all().order_by("due_date", "status", "created_at")
        if obligation_type:
            obligations = obligations.filter(obligation_type=obligation_type)
        if obligation_status:
            obligations = obligations.filter(status=obligation_status)
        if payment_entity:
            obligations = obligations.filter(payment_entity=payment_entity)
        obligation_items = [
            obligation for obligation in obligations
            if company_list_query_matches(
                query,
                obligation.title,
                obligation.get_obligation_type_display(),
                obligation.payment_entity,
                obligation.responsible,
                obligation.responsible_party,
                obligation.notes,
            )
        ] if query else obligations
        filters = [
            filter_field_payload(
                "obligation_type",
                translations["company_field_obligation_type"],
                obligation_type,
                translations.get("company_all_obligation_types", "All obligation types"),
                list_choice_payload(CompanyTaxObligation.TYPE_CHOICES),
            ),
            filter_field_payload(
                "status",
                translations["company_field_status"],
                obligation_status,
                translations.get("company_all_obligation_statuses", "All obligation statuses"),
                list_choice_payload(CompanyTaxObligation.STATUS_CHOICES),
            ),
            filter_field_payload(
                "payment_entity",
                translations["company_field_payment_entity"],
                payment_entity,
                translations.get("company_all_payment_entities", "All payment entities"),
                dynamic_choice_payload(obligations.exclude(payment_entity="").values_list("payment_entity", flat=True).distinct().order_by("payment_entity")),
            ),
        ]
        bulk_fields = [
            bulk_field_payload(
                "bulk_bank_account",
                translations["company_field_bank_account"],
                translations.get("company_bank_no_specific_account", "No specific account"),
                [
                    {"code": str(account.pk), "label": str(account.label)}
                    for account in profile.bank_accounts.all()
                ],
            ),
        ]
        items, pagination = paginated_list_payload(obligation_items, request, company_obligation_list_payload)
        empty_message = translations.get("company_no_obligations_found", "No fiscal obligations found.")
    else:
        items_qs = company_resource_queryset(profile, config).order_by("-pk")
        search_fields = config.get("search", ())
        if query:
            items_qs = [
                item for item in items_qs
                if any(query.casefold() in str(getattr(item, field, "") or "").casefold() for field in search_fields)
            ]
        items, pagination = paginated_list_payload(items_qs, request, lambda item: company_generic_list_payload(item, config))

    return {
        "profile": company_profile_payload(profile, request),
        "resource": company_resource_meta(resource, config, translations),
        "items": items,
        "query": query,
        "filters": filters,
        "bulkFields": bulk_fields,
        "bulkDeleteEnabled": can_bulk_delete,
        "bulkDeleteConfirm": translations["company_bulk_delete_confirm"],
        "bulkPayEnabled": resource == "obligations",
        "emptyMessage": empty_message,
        "pagination": pagination,
        "summary": summary,
    }


def request_data_values(data, name):
    if hasattr(data, "getlist"):
        return [value for value in data.getlist(name) if str(value).strip()]
    value = data.get(name)
    if isinstance(value, list):
        return [item for item in value if str(item).strip()]
    if value in (None, ""):
        return []
    return [value]


def request_data_value(data, name):
    values = request_data_values(data, name)
    return str(values[0]) if values else ""


def company_resource_bulk_response(profile, resource, data, translations, created_by):
    selected_ids = [
        int(raw_id)
        for raw_id in request_data_values(data, "item_ids")
        if str(raw_id).isdigit()
    ]
    if not selected_ids:
        return Response({"detail": translations.get(f"company_{resource.replace('-', '_')}_select_one", translations["company_select_items_bulk_hint"])}, status=status.HTTP_400_BAD_REQUEST)

    config = COMPANY_RESOURCE_CONFIG[resource]
    queryset = company_resource_queryset(profile, config).filter(id__in=selected_ids)
    if request_data_value(data, "bulk_delete") == "1":
        if resource == "records" and queryset.filter(settlement_parent__isnull=False).exists():
            return Response({"detail": "As parcelas não podem ser eliminadas em lote. Elimine o movimento original."}, status=status.HTTP_400_BAD_REQUEST)
        deleted_count, deactivated_count, protected_count, failed_count = delete_company_instances(list(queryset))
        details = []
        if deleted_count:
            details.append(translations["company_items_deleted"].format(count=deleted_count))
        if deactivated_count:
            details.append(translations["company_items_deactivated"].format(count=deactivated_count))
        if protected_count:
            details.append(translations["company_items_delete_blocked"].format(count=protected_count))
        if failed_count:
            details.append(translations["company_items_delete_failed"].format(count=failed_count))
        return Response({
            "detail": " ".join(details),
            "deletedCount": deleted_count,
            "deactivatedCount": deactivated_count,
            "protectedCount": protected_count,
            "failedCount": failed_count,
        })

    if resource == "obligations" and request_data_value(data, "bulk_pay") == "1":
        bank_account_id = request_data_value(data, "bulk_bank_account")
        bank_account = profile.bank_accounts.filter(pk=bank_account_id).first() if bank_account_id.isdigit() else None
        if bank_account_id and bank_account is None:
            return Response({"detail": "Bank account not available."}, status=status.HTTP_400_BAD_REQUEST)
        paid_count = 0
        skipped_count = 0
        for obligation in queryset.order_by("due_date", "pk"):
            if obligation.status in {"paid", "not_applicable"}:
                skipped_count += 1
                continue
            try:
                pay_company_tax_obligation(
                    profile,
                    obligation,
                    created_by=created_by,
                    bank_account=bank_account,
                    translations=translations,
                )
                paid_count += 1
            except ValidationError:
                skipped_count += 1
        return Response({
            "paidCount": paid_count,
            "skippedCount": skipped_count,
            "detail": translations.get("company_obligations_paid", "{count} fiscal obligations paid.").format(count=paid_count),
        })

    update_fields = {}
    updated_count = 0
    if resource == "records":
        payment_status = request_data_value(data, "bulk_payment_status")
        accounting_status = request_data_value(data, "bulk_accounting_status")
        if payment_status in company_choice_values(CompanyFinancialRecord.PAYMENT_STATUS_CHOICES):
            update_fields["payment_status"] = payment_status
        if accounting_status in company_choice_values(CompanyFinancialRecord.ACCOUNTING_STATUS_CHOICES):
            update_fields["accounting_status"] = accounting_status
    elif resource == "documents":
        document_type = request_data_value(data, "bulk_document_type")
        document_status = request_data_value(data, "bulk_status")
        accounting_status = request_data_value(data, "bulk_accounting_status")
        workspace = request_data_value(data, "bulk_workspace")
        tag_id = request_data_value(data, "bulk_tag")
        if document_type in company_choice_values(CompanyDocument.DOCUMENT_TYPE_CHOICES):
            update_fields["document_type"] = document_type
        if document_status in company_choice_values(CompanyDocument.STATUS_CHOICES):
            update_fields["status"] = document_status
        if accounting_status in company_choice_values(CompanyDocument.ACCOUNTING_STATUS_CHOICES):
            update_fields["accounting_status"] = accounting_status
        if workspace in company_choice_values(CompanyDocument.WORKSPACE_CHOICES):
            update_fields["workspace"] = workspace
        if str(tag_id).isdigit():
            tag = profile.document_tags.filter(pk=tag_id).first()
            if tag:
                for document in queryset:
                    document.tags.add(tag)
                updated_count = queryset.count()
    elif resource == "employees":
        role = request_data_value(data, "bulk_role")
        is_active = request_data_value(data, "bulk_is_active")
        if role in company_choice_values(CompanyEmployee.ROLE_CHOICES):
            update_fields["role"] = role
        if is_active in {"true", "false"}:
            update_fields["is_active"] = is_active == "true"
    elif resource == "vehicles":
        ownership = request_data_value(data, "bulk_ownership")
        is_active = request_data_value(data, "bulk_is_active")
        if ownership in company_choice_values(CompanyVehicle.OWNERSHIP_CHOICES):
            update_fields["ownership"] = ownership
        if is_active in {"true", "false"}:
            update_fields["is_active"] = is_active == "true"
    elif resource == "infrastructures":
        kind = request_data_value(data, "bulk_kind")
        is_active = request_data_value(data, "bulk_is_active")
        if kind in company_choice_values(CompanyInfrastructure.KIND_CHOICES):
            update_fields["kind"] = kind
        if is_active in {"true", "false"}:
            update_fields["is_active"] = is_active == "true"
    elif resource == "bank-accounts":
        is_default = request_data_value(data, "bulk_is_default")
        if is_default == "default":
            if len(selected_ids) != 1:
                return Response({"detail": translations["company_bank_accounts_choose_single_default"]}, status=status.HTTP_400_BAD_REQUEST)
            with db_transaction.atomic():
                profile.bank_accounts.update(is_default=False)
                updated_count = profile.bank_accounts.filter(id=selected_ids[0]).update(is_default=True)
        elif is_default == "not_default":
            update_fields["is_default"] = False
    elif resource == "counterparties":
        kind = request_data_value(data, "bulk_kind")
        if kind in company_choice_values(CompanyCounterparty.KIND_CHOICES):
            update_fields["kind"] = kind

    if update_fields:
        if resource == "records":
            with db_transaction.atomic():
                # The record queryset joins nullable relations (employee, account, counterparty and document).
                # PostgreSQL rejects locking the nullable side of those outer joins, so lock only the records.
                locked_items = list(queryset.select_for_update(of=("self",)))
                if any(item.merged_into_id for item in locked_items):
                    return Response({"detail": "Os movimentos unificados são mantidos para auditoria e não podem ser alterados em lote."}, status=status.HTTP_400_BAD_REQUEST)
                if any(item.settlement_parent_id for item in locked_items):
                    return Response({"detail": "As parcelas não podem ser alteradas em lote."}, status=status.HTTP_400_BAD_REQUEST)
                if "payment_status" in update_fields and any(
                    item.merged_into_id or item.settlement_parent_id or item.payer_employee_id or item.calculation_source in {"employee_reimbursement", "employee_reimbursement_correction", "service_receipt", "qr_withholding"}
                    or (item.calculation_source == "qr_invoice" and item.withholding_amount > ZERO)
                    or item.service_receipts.filter(voided_at__isnull=True).exists()
                    or item.service_invoices.exists()
                    for item in locked_items
                ):
                    return Response({"detail": "Employee expenses, reimbursements, service receipts and QR withholding movements cannot be changed through bulk payment status."}, status=status.HTTP_400_BAD_REQUEST)
                if "payment_status" in update_fields and any(
                    item.balance_managed and item.payment_status != update_fields["payment_status"]
                    and item.bank_statement_lines.filter(status="matched").exists()
                    for item in locked_items
                ):
                    return Response({"detail": "Unmatch the bank statement before changing payment status."}, status=status.HTTP_400_BAD_REQUEST)
                if "payment_status" in update_fields and any(
                    item.settlement_history and item.payment_status != update_fields["payment_status"]
                    for item in locked_items
                ):
                    return Response({"detail": "O estado de um pagamento parcial concluído não pode ser alterado em lote."}, status=status.HTTP_400_BAD_REQUEST)
                for item in locked_items:
                    for field_name, value in update_fields.items():
                        setattr(item, field_name, value)
                    item.save(update_fields=[*update_fields, "updated_at"])
                    sync_manual_expense_balance(item)
                    updated_count += 1
        else:
            updated_count = queryset.update(**update_fields)
    if not update_fields and not updated_count:
        return Response({"detail": translations.get(f"company_{resource.replace('-', '_')}_choose_action", "Choose an action for the selected items.")}, status=status.HTTP_400_BAD_REQUEST)
    updated_key = f"company_{resource.replace('-', '_')}_bulk_updated"
    return Response({"detail": translations.get(updated_key, translations["company_records_bulk_updated"]).format(count=updated_count), "updatedCount": updated_count})


def company_document_link_options(profile, document):
    records = company_missing_document_records(profile).filter(document__isnull=True)[:80]
    obligations = (
        profile.tax_obligations
        .filter(associated_document__isnull=True)
        .order_by("due_date")[:80]
    )
    return {
        "downloadUrl": f"/tracker/company/documents/{document.pk}/download/" if document.file else "",
        "externalUrl": document.source_url,
        "records": [
            {
                "id": record.pk,
                "label": company_missing_document_record_label(record),
            }
            for record in records
        ],
        "obligations": [
            {
                "id": obligation.pk,
                "label": " · ".join(filter(None, [
                    date_value(obligation.due_date),
                    str(obligation.title or ""),
                ])),
            }
            for obligation in obligations
        ],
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


def repeated_company_record_initial(form, record):
    initial = {}
    for name in form.fields:
        if not hasattr(record, name):
            continue
        value = getattr(record, name)
        if hasattr(value, "pk"):
            value = str(value.pk)
        elif isinstance(value, (datetime, date)):
            value = value.isoformat()
        elif isinstance(value, Decimal):
            value = money(value)
        elif value is None:
            value = ""
        initial[name] = value

    # A repeated movement starts unpaid and must never copy its source document.
    initial["payment_status"] = "unpaid"
    initial["payer_employee"] = ""
    initial["payment_date"] = ""
    initial["document"] = ""
    initial["is_scheduled"] = bool(record.is_scheduled)
    initial["scheduled_for"] = date_value(record.scheduled_for or record.due_date) or ""
    return initial


def company_form_data(request, form):
    data = request.data.copy()
    if (
        request.method == "PATCH"
        and "document" in form.fields
        and "document" not in data
        and getattr(form.instance, "pk", None)
    ):
        data["document"] = form.instance.document_id or ""
    for name, field in form.fields.items():
        if isinstance(field.widget, forms.CheckboxInput) and name not in data:
            data[name] = False
    if request.method == "PATCH" and isinstance(form.instance, CompanyEmployee):
        if "default_gross_salary" not in data:
            data["default_gross_salary"] = form.instance.default_gross_salary
        if "hourly_rate_override" not in data:
            data["hourly_rate_override"] = form.instance.hourly_rate_override or ""
    return data


def save_company_form(config, profile, request, instance=None):
    creating = instance is None
    files = request.FILES.copy() if request.FILES else None
    if files:
        for field_name in list(files):
            uploaded_files = [uploaded for uploaded in files.getlist(field_name) if uploaded.size > 0]
            if uploaded_files:
                files.setlist(field_name, uploaded_files)
            else:
                files.pop(field_name, None)
    empty_form = company_form_for_config(config, profile, instance=instance, creating=creating, invited_by=request.user)
    form = company_form_for_config(
        config,
        profile,
        data=company_form_data(request, empty_form),
        files=files or None,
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
    with db_transaction.atomic():
        if isinstance(item, CompanyFinancialRecord):
            save_manual_expense(item, creating=creating)
            uploaded_document = form.cleaned_data.get("document_upload")
            if uploaded_document:
                document_type = {
                    "income": "issued_invoice",
                    "expense": "received_invoice",
                    "payroll": "payroll",
                    "tax": "tax_proof",
                }.get(item.record_type, "other")
                document = CompanyDocument.objects.create(
                    profile=profile,
                    uploaded_by=request.user,
                    title=str(item.description or uploaded_document.name)[:180],
                    file=uploaded_document,
                    document_type=document_type,
                    category=item.category or "",
                    counterparty=item.counterparty,
                    project=item.project,
                    issue_date=item.issue_date,
                    invoice_number=item.invoice_number or "",
                    extracted_supplier_nif=((item.counterparty_tax_id or (item.counterparty.nif if item.counterparty_id else ""))[:16]) if item.record_type == "expense" else "",
                    extracted_total=item.total_amount + item.withholding_amount,
                    status="to_review",
                    accounting_status="to_review",
                    notes=item.notes or "",
                )
                item.document = document
                item.save(update_fields=["document", "updated_at"])
        else:
            item.save()
        if hasattr(form, "save_m2m"):
            form.save_m2m()
    if isinstance(item, CompanyMembership):
        form.ensure_employee_link(item)
    return item, form


def company_document_record_link_field(records, selected_record_id, translations):
    return {
        "name": "link_record_id",
        "label": translations.get("company_missing_document_select", "Attach this document to"),
        "type": "select",
        "required": False,
        "value": str(selected_record_id or ""),
        "choices": [
            {
                "code": "",
                "label": translations.get("company_document_no_record_link", "Do not link now"),
            },
            *[
                {"code": str(record.pk), "label": company_missing_document_record_label(record)}
                for record in records
            ],
        ],
        "helpText": translations.get(
            "company_missing_documents_select_help",
            "Only movements that still need a document are listed. Mileage records do not require documents.",
        ),
    }


def company_document_form_context(profile, request, translations):
    records = list(company_missing_document_records(profile)[:80])
    linkable_records = [record for record in records if record.document_id is None]
    requested_record_id = str(request.query_params.get("record") or "")
    selected_record_id = ""
    if requested_record_id.isdigit() and any(record.pk == int(requested_record_id) for record in linkable_records):
        selected_record_id = requested_record_id
    return {
        "missingDocumentRecords": [
            company_missing_document_record_payload(record)
            for record in records
        ],
        "selectedMissingRecordId": int(selected_record_id) if selected_record_id else None,
        "linkRecordField": company_document_record_link_field(linkable_records, selected_record_id, translations),
        "existingDocuments": [
            company_document_payload(document)
            for document in profile.documents.only(
                "id",
                "title",
                "document_type",
                "category",
                "counterparty",
                "issue_date",
                "invoice_number",
                "extracted_supplier_nif",
                "extracted_total",
                "extracted_base_amount",
                "extracted_vat_amount",
                "extracted_withholding_amount",
                "status",
                "accounting_status",
                "workspace",
                "source_url",
                "project",
            )[:100]
        ],
    }


def company_document_link_record_from_request(profile, data):
    record_id = request_data_value(data, "link_record_id")
    if not record_id:
        return None, True
    if not record_id.isdigit():
        return None, False
    record = company_missing_document_records(profile).filter(pk=int(record_id), document__isnull=True).first()
    return record, record is not None


def decimal_request_value(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(",", ".")).quantize(Decimal("0.01"))
    except (ArithmeticError, TypeError, ValueError):
        return None


def document_amounts_from_request(data):
    total = decimal_request_value(request_data_value(data, "extracted_total"))
    base = decimal_request_value(request_data_value(data, "extracted_base_amount"))
    vat = decimal_request_value(request_data_value(data, "extracted_vat_amount"))
    withholding = decimal_request_value(request_data_value(data, "extracted_withholding_amount"))
    if total is None and base is not None:
        total = base + (vat or ZERO)
    return {
        "total": total,
        "base": base,
        "vat": vat,
        "withholding": withholding,
    }


def document_amounts(document):
    return {
        "total": document.extracted_total,
        "base": document.extracted_base_amount,
        "vat": document.extracted_vat_amount,
        "withholding": document.extracted_withholding_amount,
    }


def resolve_document_amounts_for_record(record, amounts, resolution, note, translations, persist=True):
    document_total = amounts["total"]
    movement_total = record.total_amount + record.withholding_amount
    if document_total is None or document_total == movement_total:
        return
    if not resolution:
        raise ValidationError(translations.get(
            "company_document_amount_resolution_required",
            "The document and movement amounts differ. Choose whether to keep the movement amount or use the document amount.",
        ))
    if resolution not in {"keep", "replace"}:
        raise ValidationError("Invalid document amount resolution.")
    if resolution == "keep":
        if not str(note or "").strip():
            raise ValidationError(translations.get(
                "company_document_discrepancy_note_required",
                "Add an explanatory note to keep the movement amount.",
            ))
        reason = str(note).strip()
        updated_notes = "\n".join(filter(None, [
            str(record.notes or "").strip(),
            translations.get(
                "company_document_amount_note",
                "Document amount differs from movement: {note}",
            ).format(note=reason),
        ]))
        if persist:
            record.notes = updated_notes
            record.save(update_fields=["notes", "updated_at"])
        return

    if not persist:
        return

    base = amounts["base"]
    vat = amounts["vat"]
    withholding = amounts["withholding"]
    if base is None:
        base = document_total - (vat or ZERO)
    record.amount_without_vat = max(base, ZERO)
    record.vat_amount = max(vat or ZERO, ZERO)
    record.withholding_amount = max(withholding or ZERO, ZERO)
    record.total_amount = max(document_total - record.withholding_amount, ZERO)
    record.save(update_fields=[
        "amount_without_vat",
        "vat_amount",
        "withholding_amount",
        "total_amount",
        "updated_at",
    ])


def user_can_access_company_resource(request, profile, config, access=None):
    if access is None:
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
            "companyAccess": company_access(request),
            "companies": [
                {"id": profile.pk, "displayName": str(profile.display_name)}
                for profile in CompanyProfile.objects.filter(
                    Q(owner=request.user) | Q(memberships__user=request.user, memberships__is_active=True)
                ).distinct().order_by("pk")
            ],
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
            "projectId": item.project_id,
            "projectName": str(item.project.name) if item.project else "",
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
        "projectId": transaction.project_id,
        "projectName": str(transaction.project.name) if transaction.project else "",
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
        page_size = requested_page_size(request.query_params.get("page_size"), 5)

        year_start = make_aware(datetime(today.year, 1, 1))
        next_year_start = make_aware(datetime(today.year + 1, 1, 1))
        annual_transactions = Transaction.objects.filter(
            user=request.user,
            team__isnull=True,
            date__gte=year_start,
            date__lt=next_year_start,
        ).filter(Q(project__isnull=True) | Q(project__show_in_main_movements=True))
        annual_transaction_totals = annual_transactions.aggregate(
            income=Sum("amount", filter=Q(transaction_type="add")),
            expenses=Sum("amount", filter=Q(transaction_type="expense")),
            count=Count("pk"),
        )
        annual_contribution_totals = Contribution.objects.filter(
            user=request.user,
            excluded=False,
            transaction__date__gte=year_start,
            transaction__date__lt=next_year_start,
        ).aggregate(
            income=Sum("amount", filter=Q(transaction__transaction_type="add")),
            expenses=Sum("amount", filter=Q(transaction__transaction_type="expense")),
            count=Count("pk"),
        )
        annual_income = (annual_transaction_totals["income"] or ZERO) + (annual_contribution_totals["income"] or ZERO)
        annual_expenses = (annual_transaction_totals["expenses"] or ZERO) + (annual_contribution_totals["expenses"] or ZERO)

        transaction_queryset = (
            Transaction.objects
            .filter(user=request.user, team__isnull=True, date__range=[start_date, end_date])
            .filter(Q(project__isnull=True) | Q(project__show_in_main_movements=True))
        )
        contribution_queryset = (
            Contribution.objects
            .filter(user=request.user, excluded=False, transaction__date__range=[start_date, end_date])
        )
        transaction_summary = transaction_queryset.aggregate(
            count=Count("pk"), income=Sum("amount", filter=Q(transaction_type="add")),
            expenses=Sum("amount", filter=Q(transaction_type="expense")),
        )
        contribution_summary = contribution_queryset.aggregate(
            count=Count("pk"), income=Sum("amount", filter=Q(transaction__transaction_type="add")),
            expenses=Sum("amount", filter=Q(transaction__transaction_type="expense")),
        )
        total_rows = (transaction_summary["count"] or 0) + (contribution_summary["count"] or 0)
        num_pages = max(1, (total_rows + page_size - 1) // page_size)
        try:
            page_number = int(request.query_params.get("page", 1))
        except (TypeError, ValueError):
            page_number = 1
        page_number = min(max(page_number, 1), num_pages)
        end_index = page_number * page_size
        transactions = list(transaction_queryset.select_related("team", "project").order_by("-date", "-pk")[:end_index])
        contributions = list(contribution_queryset.select_related("transaction", "transaction__team").order_by("-transaction__date", "-pk")[:end_index])
        combined = sorted(
            transactions + contributions,
            key=lambda item: (
                item.date if isinstance(item, Transaction) else item.transaction.date,
                1 if isinstance(item, Transaction) else 0,
                item.pk,
            ),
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
            "currentBalance": money(
                (transaction_summary["income"] or ZERO) - (transaction_summary["expenses"] or ZERO)
                + (contribution_summary["income"] or ZERO) - (contribution_summary["expenses"] or ZERO)
            ),
            "annualSummary": {
                "year": today.year,
                "income": money(annual_income),
                "expenses": money(annual_expenses),
                "net": money(annual_income - annual_expenses),
                "transactionCount": (annual_transaction_totals["count"] or 0) + (annual_contribution_totals["count"] or 0),
            },
            "startDate": start_date_str,
            "endDate": end_date_str,
            "transactions": [transaction_row(item) for item in combined[(page_number - 1) * page_size:page_number * page_size]],
            "pagination": {
                "page": page_number, "pageSize": page_size, "total": total_rows,
                "numPages": num_pages, "hasPrevious": page_number > 1, "hasNext": page_number < num_pages,
            },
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


class InvestmentsView(APIView):
    @extend_schema(responses=InvestmentsPayloadSerializer)
    def get(self, request):
        return Response(investments_payload(
            request.user,
            request.query_params.get("page", 1),
            requested_page_size(request.query_params.get("page_size"), 5),
        ))

    def post(self, request):
        form = PersonalInvestmentForm(raw_form_payload(request))
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        investment = form.save(commit=False)
        investment.user = request.user
        investment.save()
        return Response(investment_payload(investment), status=status.HTTP_201_CREATED)


class InvestmentDetailView(APIView):
    def get_object(self, request, pk):
        return get_object_or_404(PersonalInvestment, pk=pk, user=request.user)

    def get(self, request, pk):
        return Response({
            "investment": investment_payload(self.get_object(request, pk)),
            **investment_choices_payload(),
        })

    def patch(self, request, pk):
        investment = self.get_object(request, pk)
        form = PersonalInvestmentForm(raw_form_payload(request), instance=investment)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        form.save()
        return Response(investment_payload(investment))

    def delete(self, request, pk):
        investment = self.get_object(request, pk)
        investment.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InvestmentContributionInput(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    contribution_date = serializers.DateField()


class InvestmentContributionView(APIView):
    def post(self, request, pk):
        serializer = InvestmentContributionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data["contribution_date"] > localdate():
            return Response({"detail": "A data do reforço não pode ser futura."}, status=status.HTTP_400_BAD_REQUEST)
        with db_transaction.atomic():
            investment = get_object_or_404(
                PersonalInvestment.objects.select_for_update(), pk=pk, user=request.user,
            )
            if investment.status != "active":
                return Response({"detail": "Só é possível reforçar um investimento ativo."}, status=status.HTTP_400_BAD_REQUEST)
            if data["contribution_date"] < investment.start_date:
                return Response({"detail": "A data do reforço não pode ser anterior ao início do investimento."}, status=status.HTTP_400_BAD_REQUEST)
            max_amount = Decimal("999999999999.99")
            if investment.initial_amount + data["amount"] > max_amount or investment.current_value + data["amount"] > max_amount:
                return Response({"detail": "O reforço excede o valor máximo suportado."}, status=status.HTTP_400_BAD_REQUEST)
            PersonalInvestmentContribution.objects.create(
                investment=investment,
                amount=data["amount"],
                contribution_date=data["contribution_date"],
            )
            investment.initial_amount += data["amount"]
            investment.current_value += data["amount"]
            investment.save(update_fields=["initial_amount", "current_value", "updated_at"])
        return Response(investment_payload(investment), status=status.HTTP_201_CREATED)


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
            "user": {**user_payload(request.user), "nif": str(request.user.nif or "")},
            "profilePictureChoices": get_profile_pictures(),
            "languageChoices": choice_payload(request.user.LANGUAGES),
            "companyInvitations": [company_invitation_payload(invitation) for invitation in invitations],
        })

    def patch(self, request):
        payload = {
            "username": request.data.get("username", request.user.username),
            "email": request.data.get("email", request.user.email),
            "nif": request.data.get("nif", request.user.nif),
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
        return Response({"user": {**user_payload(user), "nif": str(user.nif or "")}})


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
        action = (request.data.get("action") or "").strip().lower()
        try:
            with db_transaction.atomic():
                invitation = get_object_or_404(
                    CompanyMembershipInvitation.objects.select_for_update(of=("self",)).select_related("profile", "invited_user", "invited_by", "employee"),
                    pk=pk,
                    invited_user=request.user,
                )
                if action == "accept":
                    membership = invitation.accept(request.user)
                    return Response({
                        "invitation": company_invitation_payload(invitation),
                        "companyAccess": company_access(request),
                        "membershipId": membership.pk if membership else None,
                    })
                if action == "decline":
                    invitation.decline(request.user)
                    return Response({"invitation": company_invitation_payload(invitation)})
        except ValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Choose accept or decline."}, status=status.HTTP_400_BAD_REQUEST)


class CompanyInvitationCancelView(APIView):
    def delete(self, request, pk):
        profile = get_user_company_profile(request, "can_manage_members")
        if profile is None:
            return Response({"detail": "Company not available."}, status=status.HTTP_404_NOT_FOUND)
        with db_transaction.atomic():
            invitation = profile.membership_invitations.select_for_update().filter(
                pk=pk, status=CompanyMembershipInvitation.STATUS_PENDING,
            ).first()
            if invitation is None:
                return Response({"detail": "Pending invitation not found."}, status=status.HTTP_404_NOT_FOUND)
            invitation.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TransactionOptionsView(APIView):
    def get(self, request):
        return Response(transaction_options_payload(request.user))


def personal_bank_statement_payload(user):
    lines = list(
        user.bank_statement_lines.prefetch_related("allocations__transaction")
        .order_by("-transaction_date", "-imported_at")
    )
    return {
        "categoryChoices": category_choice_payload(getattr(user, "language", "en")),
        "lines": [
            {
                "id": line.pk,
                "label": str(line.label or ""),
                "reference": str(line.reference or ""),
                "transactionDate": date_value(line.transaction_date),
                "amount": money(line.amount),
                "absoluteAmount": money(abs(line.amount)),
                "isInflow": line.amount > ZERO,
                "status": line.status,
                "allocatedAmount": money(sum((item.amount for item in line.allocations.all()), ZERO)),
                "remainingAmount": money(abs(line.amount) - sum((item.amount for item in line.allocations.all()), ZERO)),
                "transactions": [
                    {
                        "id": item.transaction.transaction_hash,
                        "description": str(item.transaction.description),
                        "amount": money(item.amount),
                    }
                    for item in line.allocations.all()
                ],
            }
            for line in lines
        ],
    }


class PersonalBankStatementView(APIView):
    def get(self, request):
        return Response(personal_bank_statement_payload(request.user))

    def post(self, request):
        action = request.data.get("action") or "import"
        if action == "import":
            uploaded_file = request.FILES.get("statement_file")
            if not uploaded_file:
                return Response({"detail": "Selecione um extrato bancário CSV."}, status=status.HTTP_400_BAD_REQUEST)
            try:
                parsed_rows = list(parse_bank_statement_file(uploaded_file))
            except (OSError, UnicodeDecodeError, ValueError):
                parsed_rows = []
            if not parsed_rows:
                return Response({"detail": "O extrato não contém movimentos válidos."}, status=status.HTTP_400_BAD_REQUEST)
            created = skipped = 0
            for row in parsed_rows:
                _line, was_created = PersonalBankStatementLine.objects.get_or_create(
                    user=request.user,
                    import_fingerprint=bank_statement_fingerprint(request.user, None, row),
                    defaults={
                        "transaction_date": row["transaction_date"],
                        "label": row["label"],
                        "reference": row["reference"],
                        "amount": row["amount"],
                    },
                )
                if was_created:
                    created += 1
                else:
                    skipped += 1
            payload = personal_bank_statement_payload(request.user)
            payload["message"] = f"{created} movimento(s) importado(s); {skipped} duplicado(s) ignorado(s)."
            return Response(payload, status=status.HTTP_201_CREATED)

        line_id = request.data.get("line_id")
        line = PersonalBankStatementLine.objects.filter(pk=line_id, user=request.user).first() if str(line_id).isdigit() else None
        if line is None:
            return Response({"detail": "Linha bancária indisponível."}, status=status.HTTP_404_NOT_FOUND)
        if action == "ignore":
            if line.status != "unmatched":
                return Response({"detail": "Apenas linhas por criar podem ser ignoradas."}, status=status.HTTP_400_BAD_REQUEST)
            line.status = "ignored"
            line.save(update_fields=["status"])
            return Response(personal_bank_statement_payload(request.user))
        if action != "create":
            return Response({"detail": "Ação desconhecida."}, status=status.HTTP_400_BAD_REQUEST)
        if line.status != "unmatched":
            return Response({"detail": "Esta linha já foi tratada."}, status=status.HTTP_400_BAD_REQUEST)
        allocated = sum((item.amount for item in line.allocations.all()), ZERO)
        remaining = abs(line.amount) - allocated
        try:
            amount = decimal_money(request.data.get("amount") or remaining)
        except (ArithmeticError, TypeError, ValueError):
            return Response({"detail": "Indique um valor válido."}, status=status.HTTP_400_BAD_REQUEST)
        if amount <= ZERO or amount > remaining:
            return Response({"detail": "O valor deve ser positivo e não exceder o montante restante."}, status=status.HTTP_400_BAD_REQUEST)
        description = str(request.data.get("description") or line.label).strip()[:255]
        category = str(request.data.get("category") or "")
        valid_categories = {str(item["code"]) for item in category_choice_payload(request.user.language)}
        if category not in valid_categories:
            return Response({"detail": "Selecione uma categoria válida."}, status=status.HTTP_400_BAD_REQUEST)
        with db_transaction.atomic():
            line = PersonalBankStatementLine.objects.select_for_update().get(pk=line.pk, user=request.user)
            if line.status != "unmatched":
                return Response({"detail": "Esta linha já foi tratada."}, status=status.HTTP_400_BAD_REQUEST)
            current_allocated = sum((item.amount for item in line.allocations.all()), ZERO)
            current_remaining = abs(line.amount) - current_allocated
            if amount > current_remaining:
                return Response(
                    {"detail": "O valor já não está disponível na linha bancária."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            personal_transaction = Transaction.objects.create(
                user=request.user,
                description=description,
                amount=amount,
                category=category,
                transaction_type="add" if line.amount > ZERO else "expense",
            )
            Transaction.objects.filter(pk=personal_transaction.pk).update(
                date=make_aware(datetime.combine(line.transaction_date, datetime.min.time()))
            )
            PersonalBankStatementAllocation.objects.create(
                line=line, transaction=personal_transaction, amount=amount,
            )
            if amount == current_remaining:
                line.status = "matched"
                line.save(update_fields=["status"])
            apply_personal_transaction_goal_progress(request.user, personal_transaction)
        return Response(personal_bank_statement_payload(request.user), status=status.HTTP_201_CREATED)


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
        teams = request.user.teams.select_related("creator").prefetch_related(
            Prefetch("users", queryset=CustomUser.objects.order_by("username"), to_attr="ordered_members")
        ).order_by("name")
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
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        payload = team_detail_payload(request, team)
        payload["detail"] = translations.get("team_settlement_recorded", "Settlement recorded.")
        return Response(payload)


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
    outstanding = (
        record.total_amount - (record.previously_settled_amount or ZERO)
        - sum((Decimal(item["amount"]) for item in record.settlement_history), ZERO)
        if record.payment_status != "paid" else None
    )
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
        "counterpartyTaxId": str(record.counterparty_tax_id or ""),
        "bankAccount": str(record.bank_account.label) if record.bank_account else "",
        "bankAccountId": record.bank_account_id,
        "payerEmployee": str(record.payer_employee.name) if record.payer_employee_id else "",
        "isReimbursementCorrection": record.calculation_source == "employee_reimbursement_correction",
        "documentId": record.document_id,
        "projectId": record.project_id,
        "projectName": str(record.project.name) if record.project else "",
        "paymentStatus": record.payment_status,
        "paymentStatusLabel": company_display(record, "payment_status", record.payment_status),
        "canMarkPaid": company_record_can_mark_paid(record),
        "outstandingAmount": money(outstanding) if outstanding is not None else None,
        "accountingStatus": record.accounting_status,
        "accountingStatusLabel": company_display(record, "accounting_status", record.accounting_status),
        "amountWithoutVat": money(record.amount_without_vat),
        "vatAmount": money(record.vat_amount),
        "withholdingAmount": money(record.withholding_amount),
        "totalAmount": money(record.total_amount),
        "displayAmount": (
            money(record.settlement_remaining) if record.settlement_remaining is not None
            else None if record.payment_status == "partial" else money(record.total_amount)
        ),
        "isSettlementMovement": bool(record.settlement_parent_id),
        "isScheduled": bool(record.is_scheduled),
        "scheduledFor": date_value(record.scheduled_for),
        "isReconciled": (
            CompanyBankStatementLine.objects.filter(matched_record_id=record.settlement_parent_id, status="matched", matched_settlement_index=record.settlement_index).exists()
            if record.settlement_parent_id else bool(record.bank_reconciled_at)
        ),
        "fiscalBreakdown": record.fiscal_breakdown or {},
        "url": f"/tracker/company/records/{record.pk}/",
    }


def company_record_can_mark_paid(record):
    return (
        record.payment_status in {"issued", "sent", "unpaid", "partial", "overdue"}
        and not record.merged_into_id
        and not record.bank_reconciled_at
        and not (record.calculation_source == "service_receipt" and record.executed_at)
        and (not record.balance_amount or bool(record.settlement_history))
        and not (record.payer_employee_id and record.payment_status == "partial")
        and record.calculation_source != "employee_reimbursement_correction"
    )


def company_missing_document_record_label(record):
    return " · ".join(filter(None, [
        date_value(record.issue_date),
        str(record.description or ""),
        money(record.total_amount),
    ]))


def company_missing_document_record_payload(record):
    return {
        "id": record.pk,
        "description": str(record.description or ""),
        "recordType": record.record_type,
        "recordTypeLabel": company_display(record, "record_type", record.record_type),
        "category": record.category or "",
        "issueDate": date_value(record.issue_date),
        "counterparty": str(record.counterparty.name) if record.counterparty else "",
        "amountWithoutVat": money(record.amount_without_vat),
        "vatAmount": money(record.vat_amount),
        "withholdingAmount": money(record.withholding_amount),
        "totalAmount": money(record.total_amount),
        "paymentStatus": record.payment_status,
        "paymentStatusLabel": company_display(record, "payment_status", record.payment_status),
        "url": f"/tracker/company/records/{record.pk}/",
        "addDocumentUrl": (
            f"/tracker/company/documents/{record.document_id}/edit/"
            if record.document_id else f"/tracker/company/documents/add/?record={record.pk}"
        ),
        "label": company_missing_document_record_label(record),
    }


def company_document_payload(document):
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
        "extractedTotal": money(document.extracted_total) if document.extracted_total is not None else "",
        "extractedBase": money(document.extracted_base_amount) if document.extracted_base_amount is not None else "",
        "extractedVat": money(document.extracted_vat_amount) if document.extracted_vat_amount is not None else "",
        "extractedWithholding": money(document.extracted_withholding_amount) if document.extracted_withholding_amount is not None else "",
        "status": document.status,
        "statusLabel": company_display(document, "status", document.status),
        "accountingStatus": document.accounting_status,
        "accountingStatusLabel": company_display(document, "accounting_status", document.accounting_status),
        "workspace": document.workspace,
        "sourceUrl": document.source_url,
        "projectId": document.project_id,
        "projectName": str(document.project.name) if document.project else "",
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
        "defaultRatePerKm": decimal_string(default_rate, "0.0001"),
    }


def payroll_result_payload(result):
    return {
        "taxableBase": money(result["taxable_base"]),
        "employeeSocialSecurityAmount": money(result["employee_social_security_amount"]),
        "employerSocialSecurityAmount": money(result["employer_social_security_amount"]),
        "withholdingAmount": money(result["withholding_amount"]),
        "netPaymentAmount": money(result["net_payment_amount"]),
        "totalCompanyCost": money(result["total_company_cost"]),
        "socialSecurityTotal": money(result["social_security_total"]),
    }


def company_payroll_calculation_payload(calculation):
    employee_name = str(calculation.employee) if calculation.employee else ""
    return {
        "id": calculation.pk,
        "employee": employee_name,
        "employeeId": calculation.employee_id,
        "paymentKind": calculation.payment_kind,
        "paymentKindLabel": calculation.get_payment_kind_display(),
        "periodMonth": date_value(calculation.period_month),
        "grossAmount": money(calculation.gross_amount),
        "taxableAllowances": money(calculation.taxable_allowances),
        "nonTaxableAllowances": money(calculation.non_taxable_allowances),
        "overtimePolicy": calculation.overtime_policy,
        "overtimeCapMinutes": calculation.overtime_cap_minutes,
        "overtimeMinutesPaid": calculation.overtime_minutes_paid,
        "overtimeAmount": money(calculation.overtime_amount),
        "hourlyRate": decimal_string(hourly_rate(calculation.employee)) if calculation.employee else "0.0000",
        "employeeSocialSecurityRate": decimal_string(calculation.employee_social_security_rate),
        "employerSocialSecurityRate": decimal_string(calculation.employer_social_security_rate),
        "withholdingRate": decimal_string(calculation.withholding_rate),
        "employeeSocialSecurityAmount": money(calculation.employee_social_security_amount),
        "employerSocialSecurityAmount": money(calculation.employer_social_security_amount),
        "withholdingAmount": money(calculation.withholding_amount),
        "netPaymentAmount": money(calculation.net_payment_amount),
        "totalCompanyCost": money(calculation.total_company_cost),
        "dueDate": date_value(calculation.due_date),
        "bankAccountId": calculation.bank_account_id,
        "scheduledRecordIds": [
            record_id for record_id in [
                calculation.net_payment_record_id,
                calculation.social_security_record_id,
                calculation.withholding_record_id,
            ]
            if record_id
        ],
    }


def company_payroll_context_payload(profile, translations):
    recent = profile.payroll_calculations.select_related("employee").order_by("-period_month", "-created_at")[:6]
    scheduled_count = profile.financial_records.filter(
        is_scheduled=True,
        calculation_source__in=["payroll_net", "payroll_social_security", "payroll_withholding"],
    ).count()
    return {
        "employeesCount": profile.employees.filter(is_active=True).count(),
        "bankAccountsCount": profile.bank_accounts.count(),
        "scheduledCount": scheduled_count,
        "recent": [company_payroll_calculation_payload(calculation) for calculation in recent],
        "emptyTitle": translations.get("company_payroll", "Payroll"),
        "emptyNote": translations.get("company_payroll_description", "Salaries, management pay and other payments with contributions and withholding."),
    }


def company_timesheet_entry_payload(entry, breakdown_rows):
    try:
        payload = preview_entry(entry, breakdown_rows)
    except ValueError:
        payload = {
            "id": entry.pk,
            "employeeId": entry.employee_id,
            "workEntity": str(entry.work_entity or ""),
            "startedAt": datetime_value(entry.started_at),
            "endedAt": datetime_value(entry.ended_at),
            "status": entry.status,
            "durationMinutes": 0,
            "overtimeMinutes": 0,
            "paidMinutes": 0,
            "unpaidMinutes": 0,
            "unpaidAmount": "0.00",
            "breakdown": [],
            "notes": str(entry.notes or ""),
        }
    payload["employee"] = str(entry.employee)
    return payload


def company_timesheet_payload(request, profile, period_start, translations):
    fiscal_settings = get_company_fiscal_settings(profile)
    rules = overtime_rules(fiscal_settings)
    next_month = period_start.replace(day=28) + timedelta(days=4)
    next_month = next_month.replace(day=1)
    entries = list(
        profile.time_entries.select_related("employee").prefetch_related("settlements")
        .filter(started_at__date__gte=period_start, started_at__date__lt=next_month)
        .order_by("started_at", "pk")
    )
    breakdown_by_employee = {}
    for employee in profile.employees.filter(is_active=True):
        breakdown_by_employee.update(period_breakdowns(profile, employee, period_start, rules))
    return {
        "profile": company_profile_payload(profile, request),
        "period": date_value(period_start),
        "periodLabel": f"{period_start:%m/%Y}",
        "employees": [
            {
                "id": employee.pk,
                "name": str(employee),
                "payBasis": employee.pay_basis,
                "monthlyHours": decimal_string(employee.contractual_monthly_hours),
                "dailyHours": decimal_string(employee.contractual_daily_hours),
                "weeklyHours": decimal_string(employee.contractual_weekly_hours),
                "hourlyRate": decimal_string(hourly_rate(employee), "0.0001"),
            }
            for employee in profile.employees.filter(is_active=True).order_by("name")
        ],
        "entries": [company_timesheet_entry_payload(entry, breakdown_by_employee.get(entry.pk, [])) for entry in entries],
        "rules": rules,
        "statusChoices": [
            {"code": code, "label": translations.get(f"company_timesheet_status_{code}", label)}
            for code, label in CompanyTimeEntry.STATUS_CHOICES
        ],
    }


def parse_company_timesheet_datetime(raw_value):
    parsed = parse_datetime(str(raw_value or "").strip())
    if parsed is None:
        raise ValidationError("Use uma data e hora válidas.")
    return make_aware(parsed) if parsed.tzinfo is None else parsed


def validate_company_timesheet_interval(profile, employee, started_at, ended_at, exclude_id=None):
    if ended_at <= started_at:
        raise ValidationError("A saída deve ser posterior à entrada.")
    duration = int((ended_at - started_at).total_seconds() // 60)
    if duration <= 0 or duration % 30:
        raise ValidationError("A duração deve ser positiva e múltipla de 30 minutos.")
    overlaps = profile.time_entries.filter(
        employee=employee,
        started_at__lt=ended_at,
        ended_at__gt=started_at,
    )
    if exclude_id:
        overlaps = overlaps.exclude(pk=exclude_id)
    if overlaps.exists():
        raise ValidationError("Este intervalo sobrepõe uma entrada já registada para o funcionário.")


class CompanyTimesheetView(APIView):
    def _profile(self, request):
        return get_user_company_profile(request, "can_manage_payroll")

    def _period(self, request):
        raw = str(request.query_params.get("month") or request.data.get("month") or "").strip()
        if raw:
            parsed = parse_date(f"{raw}-01" if len(raw) == 7 else raw)
            if parsed:
                return parsed.replace(day=1)
        return now().date().replace(day=1)

    def get(self, request):
        profile = self._profile(request)
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return Response(company_timesheet_payload(request, profile, self._period(request), translations))

    def _save(self, request, profile, entry=None):
        employee_id = str(request.data.get("employee") or request.data.get("employee_id") or "").strip()
        employee = profile.employees.filter(pk=employee_id, is_active=True).first() if employee_id.isdigit() else None
        if employee is None:
            raise ValidationError("Selecione um funcionário ativo.")
        started_at = parse_company_timesheet_datetime(request.data.get("started_at"))
        ended_at = parse_company_timesheet_datetime(request.data.get("ended_at"))
        validate_company_timesheet_interval(profile, employee, started_at, ended_at, entry.pk if entry else None)
        status_value = str(request.data.get("status") or (entry.status if entry else "approved"))
        if status_value not in {value for value, _label in CompanyTimeEntry.STATUS_CHOICES}:
            status_value = "approved"
        if entry and entry.settlements.exists():
            if entry.employee_id != employee.pk or entry.started_at != started_at or entry.ended_at != ended_at or status_value != "approved":
                raise ValidationError("Uma entrada já liquidada só pode alterar entidade ou notas.")
        values = {
            "employee": employee,
            "work_entity": str(request.data.get("work_entity") or "").strip(),
            "started_at": started_at,
            "ended_at": ended_at,
            "status": status_value,
            "notes": str(request.data.get("notes") or "").strip(),
        }
        if entry is None:
            entry = CompanyTimeEntry(profile=profile, created_by=request.user, **values)
        else:
            for key, value in values.items():
                setattr(entry, key, value)
        if status_value == "approved":
            entry.approved_by = request.user
            entry.approved_at = now()
        else:
            entry.approved_by = None
            entry.approved_at = None
        entry.save()
        return entry

    def post(self, request):
        profile = self._profile(request)
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        try:
            with db_transaction.atomic():
                entry = self._save(request, profile)
        except (ValidationError, ValueError) as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(company_timesheet_entry_payload(entry, []), status=status.HTTP_201_CREATED)

    def patch(self, request):
        profile = self._profile(request)
        entry_id = str(request.data.get("id") or "").strip()
        entry = profile.time_entries.filter(pk=entry_id).first() if profile and entry_id.isdigit() else None
        if entry is None:
            return Response({"detail": "Time entry not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            with db_transaction.atomic():
                entry = self._save(request, profile, entry=entry)
        except (ValidationError, ValueError) as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(company_timesheet_entry_payload(entry, []))

    def delete(self, request):
        profile = self._profile(request)
        entry_id = str(request.data.get("id") or request.query_params.get("id") or "").strip()
        entry = profile.time_entries.filter(pk=entry_id).first() if profile and entry_id.isdigit() else None
        if entry is None:
            return Response({"detail": "Time entry not found."}, status=status.HTTP_404_NOT_FOUND)
        if entry.settlements.exists():
            return Response({"detail": "Uma entrada já liquidada não pode ser eliminada."}, status=status.HTTP_400_BAD_REQUEST)
        entry.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def company_employee_overtime_summary(profile, employee, period_start):
    rules = overtime_rules(get_company_fiscal_settings(profile))
    breakdowns = period_breakdowns(profile, employee, period_start, rules)
    entries = profile.time_entries.filter(
        employee=employee,
        status="approved",
    ).prefetch_related("settlements")
    unpaid_minutes = 0
    unpaid_amount = ZERO
    for entry in entries:
        preview = preview_entry(entry, breakdowns.get(entry.pk, []))
        unpaid_minutes += preview["unpaidMinutes"]
        unpaid_amount += Decimal(preview["unpaidAmount"])
    return {
        "unpaidMinutes": unpaid_minutes,
        "unpaidAmount": unpaid_amount.quantize(Decimal("0.01")),
        "hourlyRate": hourly_rate(employee),
    }


def company_obligation_payload(obligation):
    if hasattr(obligation, "dashboard_payment_record_id"):
        payment_record_id = obligation.dashboard_payment_record_id
    else:
        payment_record = paid_tax_obligation_record(obligation.profile, obligation)
        payment_record_id = payment_record.pk if payment_record else None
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
        "amountToPay": money(fiscal_obligation_amount(obligation)),
        "paymentRecordId": payment_record_id,
        "paymentRecordUrl": f"/tracker/company/records/{payment_record_id}/" if payment_record_id else "",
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


def fiscal_entity_key(entity):
    normalized = unicodedata.normalize("NFKD", str(entity or "")).encode("ascii", "ignore").decode("ascii")
    normalized = re.sub(r"[^a-zA-Z0-9]+", "-", normalized).strip("-").lower()
    return normalized or "unknown"


def fiscal_obligation_is_generated(obligation):
    key = str(obligation.calculation_key or "")
    return bool(key) and (
        key.startswith("fiscal:")
        or key in {"vat", "withholding", "social_security", "irc_estimate"}
        or key.startswith("stamp_duty")
        or key.startswith("autonomous_taxation")
    )


def fiscal_obligation_amount(obligation):
    return Decimal(str(obligation.final_amount or obligation.estimated_amount or ZERO))


def fiscal_amount_already_recorded(profile, settings_obj, entity, period_start, period_end):
    source_map = {
        "social_security": "payroll_social_security",
        "withholding": "payroll_withholding",
    }
    entities = fiscal_settings_snapshot(settings_obj)["taxPaymentEntities"]
    sources = [source_map[key] for key in source_map if entity == entities.get(key)]
    if entity == entities.get("withholding"):
        sources.append("qr_withholding")
    if not sources:
        return ZERO
    total = profile.financial_records.filter(
        record_type="tax",
        calculation_source__in=sources,
    ).exclude(payment_status="cancelled").filter(
        Q(due_date__range=[period_start, period_end])
        | Q(due_date__isnull=True, issue_date__range=[period_start, period_end])
    ).aggregate(total=coalesced_sum("total_amount"))["total"]
    return decimal_money(total)


def fiscal_obligation_groups(profile, settings_obj, period_summary):
    snapshot = fiscal_settings_snapshot(settings_obj)
    social_security_entity = str(snapshot["taxPaymentEntities"].get("social_security") or "Seguranca Social")
    groups = {}
    for item in period_summary["obligations"]:
        amount = Decimal(str(item.get("amount") or "0.00"))
        if amount <= ZERO:
            continue
        entity = str(item.get("entity") or "")
        if not entity:
            continue
        group_key = fiscal_entity_key(entity)
        group = groups.setdefault(group_key, {
            "entity": entity,
            "amount": ZERO,
            "types": set(),
            "due_dates": [],
            "responsible_parties": [],
            "notes": [],
        })
        group["amount"] += amount
        group["types"].add(company_fiscal_obligation_type(str(item.get("key") or "")))
        group["responsible_parties"].append(str(item.get("responsibleParty") or ""))
        group["notes"].append(str(item.get("notes") or ""))
        period_start = date.fromisoformat(period_summary["period"]["start"])
        group["due_dates"].append(fiscal_due_date_for_key(profile, settings_obj, str(item.get("key") or ""), period_start))

    for group in groups.values():
        group["amount"] = decimal_money(group["amount"])
        group["responsible_parties"] = list(dict.fromkeys(filter(None, group["responsible_parties"])))
        group["notes"] = list(dict.fromkeys(filter(None, group["notes"])))
        group["due_date"] = min(group["due_dates"]) if group["due_dates"] else date.fromisoformat(period_summary["period"]["end"])
        group["obligation_type"] = (
            "social_security"
            if group["entity"] == social_security_entity
            else next(iter(group["types"])) if len(group["types"]) == 1 else "other"
        )
        period_label = f"{period_summary['period']['month']:02d}/{period_summary['period']['year']}"
        group["title"] = f"Impostos a pagar - {group['entity']} - {period_label}"
    return groups


@db_transaction.atomic
def create_company_fiscal_obligations(profile, settings_obj, period_summary):
    CompanyProfile.objects.select_for_update().get(pk=profile.pk)
    period = period_summary["period"]
    period_start = date.fromisoformat(period["start"])
    period_end = date.fromisoformat(period["end"])
    created = []
    for group in fiscal_obligation_groups(profile, settings_obj, period_summary).values():
        generated = [
            obligation
            for obligation in CompanyTaxObligation.objects.filter(
                profile=profile,
                period_start=period_start,
                period_end=period_end,
                payment_entity=group["entity"],
            ).order_by("created_at")
            if fiscal_obligation_is_generated(obligation)
        ]
        represented_amount = fiscal_amount_already_recorded(profile, settings_obj, group["entity"], period_start, period_end)
        paid_amount = sum(
            (fiscal_obligation_amount(obligation) for obligation in generated if obligation.status == "paid"),
            ZERO,
        )
        remaining_amount = decimal_money(group["amount"] - represented_amount - paid_amount)
        if remaining_amount <= ZERO:
            for pending_obligation in generated:
                if pending_obligation.status not in {"paid", "not_applicable"} and not paid_tax_obligation_record(profile, pending_obligation):
                    pending_obligation.delete()
            continue

        pending = [
            obligation
            for obligation in generated
            if obligation.status not in {"paid", "not_applicable"}
        ]
        existing = pending[0] if pending else None
        responsible = "owner" if group["obligation_type"] == "social_security" else "accountant"
        responsible_party = "; ".join(group["responsible_parties"])
        notes = " ".join(group["notes"])
        if existing:
            existing.obligation_type = group["obligation_type"]
            existing.title = group["title"]
            existing.calculation_key = f"fiscal:entity:{fiscal_entity_key(group['entity'])}"
            existing.due_date = group["due_date"]
            existing.responsible = responsible
            existing.estimated_amount = remaining_amount
            existing.payment_entity = group["entity"]
            existing.responsible_party = responsible_party
            existing.calculation_basis = notes
            existing.legal_reference = "Configuravel nas definicoes fiscais da empresa."
            existing.notes = notes
            existing.save(update_fields=[
                "obligation_type", "title", "calculation_key", "due_date", "responsible",
                "estimated_amount", "payment_entity", "responsible_party", "calculation_basis",
                "legal_reference", "notes", "updated_at",
            ])
            for duplicate in pending[1:]:
                duplicate.delete()
            continue

        obligation = CompanyTaxObligation.objects.create(
            profile=profile,
            obligation_type=group["obligation_type"],
            title=group["title"],
            calculation_key=f"fiscal:entity:{fiscal_entity_key(group['entity'])}",
            period_start=period_start,
            period_end=period_end,
            due_date=group["due_date"],
            responsible=responsible,
            estimated_amount=remaining_amount,
            payment_entity=group["entity"],
            responsible_party=responsible_party,
            calculation_basis=notes,
            legal_reference="Configuravel nas definicoes fiscais da empresa.",
            notes=notes,
        )
        created.append(obligation)
    return created


def sync_company_fiscal_obligations(profile, settings_obj, year=None, month=None):
    today = now().date()
    year = int(year or today.year)
    month = int(month or today.month)
    period_summary = company_tax_period_summary(profile, settings_obj, year=year, month=month)
    return create_company_fiscal_obligations(profile, settings_obj, period_summary)


def paid_tax_obligation_record(profile, obligation):
    return profile.financial_records.filter(
        record_type="tax",
        calculation_source="tax_obligation",
        calculation_source_id=obligation.pk,
    ).exclude(payment_status="cancelled").order_by("-created_at").first()


@db_transaction.atomic
def pay_company_tax_obligation(profile, obligation, created_by, bank_account=None, payment_date=None, translations=None):
    translations = translations or {}
    existing_record = profile.financial_records.select_for_update().filter(
        record_type="tax", calculation_source="tax_obligation", calculation_source_id=obligation.pk,
    ).exclude(payment_status="cancelled").order_by("-created_at").first()
    obligation = profile.tax_obligations.select_for_update().get(pk=obligation.pk)
    if existing_record is None:
        existing_record = paid_tax_obligation_record(profile, obligation)
    amount = decimal_money(obligation.final_amount or obligation.estimated_amount)
    if amount <= ZERO:
        raise ValidationError("This fiscal obligation has no amount to pay.")

    if existing_record and existing_record.payment_status == "paid":
        if obligation.status != "paid":
            obligation.status = "paid"
            obligation.save(update_fields=["status", "updated_at"])
        return existing_record, False
    if existing_record and existing_record.payment_status == "partial":
        raise ValidationError("Conclua o pagamento parcial desta obrigação nas pendências.")

    paid_on = payment_date or now().date()
    timestamp = now()
    with db_transaction.atomic():
        if bank_account:
            bank_account = profile.bank_accounts.select_for_update().get(pk=bank_account.pk)
            bank_account.current_balance = decimal_money((bank_account.current_balance or ZERO) - amount)
            bank_account.save(update_fields=["current_balance"])

        record = existing_record
        if record is None:
            entity = obligation.payment_entity or ""
            record = CompanyFinancialRecord.objects.create(
                profile=profile,
                created_by=created_by,
                record_type="tax",
                description=obligation.title,
                issue_date=paid_on,
                due_date=obligation.due_date,
                payment_date=paid_on,
                amount_without_vat=amount,
                vat_amount=ZERO,
                withholding_amount=ZERO,
                total_amount=amount,
                category=translations.get("company_tax_payment_category", "Impostos"),
                cost_center=translations.get("company_fiscal_compliance", "Fiscal"),
                payment_method=translations.get("company_state_payment", "Pagamento a entidade pública"),
                bank_account=bank_account,
                payment_status="paid",
                accounting_status="to_review",
                executed_at=timestamp if bank_account else None,
                bank_reconciled_at=timestamp if bank_account else None,
                calculation_source="tax_obligation",
                calculation_source_id=obligation.pk,
                fiscal_breakdown={},
                notes=entity,
            )
        else:
            record.payment_status = "paid"
            record.payment_date = paid_on
            record.bank_account = bank_account or record.bank_account
            record.executed_at = timestamp if bank_account else record.executed_at
            record.bank_reconciled_at = timestamp if bank_account else record.bank_reconciled_at
            record.save(update_fields=[
                "payment_status", "payment_date", "bank_account", "executed_at",
                "bank_reconciled_at", "updated_at",
            ])

        obligation.status = "paid"
        if not obligation.final_amount:
            obligation.final_amount = amount
        obligation.save(update_fields=["status", "final_amount", "updated_at"])
        ensure_next_recurring_obligation(obligation)
    return record, True


def company_fiscal_calculator_payload(request, profile, settings_obj, year=None, month=None):
    _language, translations = translations_for_language(getattr(request.user, "language", "en"))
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
            {"code": "transaction", "label": translations.get("company_fiscal_mode_transaction", "Transaction")},
            {"code": "payroll", "label": translations.get("company_fiscal_mode_payroll", "Payroll")},
            {"code": "irc", "label": "IRC"},
            {"code": "autonomous_taxation", "label": translations.get("company_fiscal_mode_autonomous", "Autonomous taxation")},
        ],
    }


def company_activity_payload(activity):
    today = now().date()
    return {
        "id": activity.pk,
        "summary": str(activity.summary or ""),
        "activityType": activity.activity_type,
        "activityTypeLabel": company_display(activity, "activity_type", activity.activity_type),
        "targetType": activity.target_type,
        "targetId": activity.target_id,
        "dueDate": date_value(activity.due_date),
        "status": activity.status,
        "statusLabel": company_display(activity, "status", activity.status),
        "assignedTo": activity.assigned_to.username if activity.assigned_to else "",
        "isLate": activity.status == "open" and activity.due_date < today,
        "url": activity_target_url(activity),
    }


def company_activities_payload(request, profile):
    _language, translations = translations_for_language(getattr(request.user, "language", "en"))
    sync_company_activities(profile, request.user)
    selected_status = request.query_params.get("status") or "open"
    activities = profile.activities.select_related("assigned_to")
    if selected_status in company_choice_values(CompanyActivity.STATUS_CHOICES):
        activities = activities.filter(status=selected_status)
    today = now().date()
    activity_counts = profile.activities.aggregate(
        open=Count("id", filter=Q(status="open")),
        late=Count("id", filter=Q(status="open", due_date__lt=today)),
        done=Count("id", filter=Q(status="done")),
        cancelled=Count("id", filter=Q(status="cancelled")),
    )
    return {
        "profile": company_profile_payload(profile, request),
        "selectedStatus": selected_status,
        "statusChoices": list_choice_payload(CompanyActivity.STATUS_CHOICES),
        "counts": {key: activity_counts[key] or 0 for key in ("open", "late", "done", "cancelled")},
        "activities": [
            company_activity_payload(activity)
            for activity in activities.order_by("due_date", "-created_at")[:80]
        ],
        "emptyMessage": translations.get("company_no_activities_status", "No activities for this status"),
    }


def company_stat(label, value, icon="", is_count=False, secondary_value=None):
    payload = {
        "label": label,
        "value": str(value) if is_count else money(value),
        "icon": icon,
        "isCount": is_count,
    }
    if secondary_value is not None:
        payload["secondaryValue"] = money(secondary_value)
    return payload


def company_dashboard_counts(profile, resources, missing_documents, scheduled_records, today):
    def count_subquery(queryset):
        counts = queryset.order_by().values("profile_id").annotate(total=Count("pk")).values("total")
        return Coalesce(Subquery(counts), Value(0), output_field=IntegerField())

    queries = {
        "missing_documents": missing_documents,
        "scheduled_records": scheduled_records,
        "unmatched_lines": profile.bank_statement_lines.filter(status="unmatched"),
        "late_activities": profile.activities.filter(status="open", due_date__lt=today),
        "due_activities": profile.activities.filter(status="open", due_date=today),
    }
    queries.update({
        f"resource_{index}": company_resource_queryset(profile, config)
        for index, (_, config) in enumerate(resources)
    })
    return CompanyProfile.objects.filter(pk=profile.pk).annotate(**{
        name: count_subquery(queryset) for name, queryset in queries.items()
    }).values(*queries).get()


def company_dashboard_payload(request, profile):
    from .company_services import pending_service_summary

    language, translations = translations_for_language(getattr(request.user, "language", "en"))
    year, month, period_start, period_end = company_period_from_request(request)
    today = now().date()
    access = company_access_context(request.user, profile)
    can_manage_records = user_can_access_company_resource(request, profile, COMPANY_RESOURCE_CONFIG["records"], access)
    resources = [
        (slug, config) for slug, config in COMPANY_RESOURCE_CONFIG.items()
        if slug in {"records", "documents"} or user_can_access_company_resource(request, profile, config, access)
    ]
    annual_records = (
        profile.financial_records
        .filter(issue_date__range=[date(year, 1, 1), date(year, 12, 31)])
        .filter(Q(project__isnull=True) | Q(project__show_in_main_movements=True))
    )
    paid_records = (
        profile.financial_records
        .filter(payment_status="paid", settlement_history=[])
        .filter(Q(project__isnull=True) | Q(project__show_in_main_movements=True))
        .annotate(report_date=Coalesce("payment_date", "issue_date"))
    )
    annual_paid = paid_records.filter(report_date__range=[date(year, 1, 1), date(year, 12, 31)])
    period_paid = paid_records.filter(report_date__range=[period_start, period_end])
    annual_totals = annual_paid.aggregate(
        income=coalesced_sum("total_amount", filter=Q(record_type="income")),
        expenses=coalesced_sum("total_amount", filter=Q(record_type__in=["expense", "payroll", "tax"])),
        period_income=coalesced_sum("total_amount", filter=Q(record_type="income", report_date__range=[period_start, period_end])),
        period_expenses=coalesced_sum("total_amount", filter=Q(record_type__in=["expense", "payroll", "tax"], report_date__range=[period_start, period_end])),
    )
    withholding = annual_records.aggregate(
        annual=coalesced_sum("withholding_amount"),
        period=coalesced_sum("withholding_amount", filter=Q(issue_date__range=[period_start, period_end])),
    )
    annual_totals["withholding"] = withholding["annual"]
    annual_income_if_paid = annual_records.filter(record_type="income", settlement_parent__isnull=True).exclude(payment_status="cancelled").aggregate(
        total=coalesced_sum("total_amount"),
    )["total"]
    invoice_item_base = CompanyServiceInvoiceItem.objects.filter(invoice_id=OuterRef("pk")).order_by().values("invoice_id").annotate(
        total=Sum("amount"),
    ).values("total")[:1]
    pending_service_invoice_totals = profile.service_invoices.filter(
        record__isnull=True,
        issue_date__range=[date(year, 1, 1), date(year, 12, 31)],
    ).annotate(
        invoice_base=Coalesce(
            "base_amount",
            Subquery(invoice_item_base, output_field=DecimalField(max_digits=12, decimal_places=2)),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        ),
    ).aggregate(
        total=coalesced_sum(F("invoice_base") + F("vat_amount") - F("withholding_amount")),
    )["total"]
    annual_income_if_paid += pending_service_invoice_totals
    period_totals = {
        "income": annual_totals["period_income"],
        "expenses": annual_totals["period_expenses"],
        "withholding": withholding["period"],
    }
    income_total = period_totals["income"]
    expense_total = period_totals["expenses"]
    result_total = income_total - expense_total
    bank_accounts = list(profile.bank_accounts.all())
    bank_balance = sum((account.current_balance for account in bank_accounts), ZERO)
    employee_balances = employee_reimbursement_balances(profile) if can_manage_records else []
    missing_document_records = company_missing_document_records(profile)
    payment_records = (
        profile.financial_records
        .filter(record_type="tax", calculation_source="tax_obligation", calculation_source_id=OuterRef("pk"))
        .exclude(payment_status="cancelled")
        .order_by("-created_at")
        .values("pk")[:1]
    )
    critical_obligations = (
        critical_company_obligations(profile, request.user, today)
        .annotate(dashboard_payment_record_id=Subquery(payment_records))
        .order_by("due_date")[:6]
    )
    upcoming_obligations = (
        profile.tax_obligations
        .filter(Q(due_date__gte=today) | Q(status__in=["pending", "preparing", "late"]))
        .select_related("associated_document")
        .annotate(dashboard_payment_record_id=Subquery(payment_records))
        .order_by("due_date")[:8]
    )
    open_activities = profile.activities.filter(status="open").select_related("assigned_to")
    scheduled_records = (
        profile.financial_records
        .filter(is_scheduled=True)
        .exclude(calculation_source="mileage")
        .exclude(payment_status__in=["paid", "cancelled"])
        .select_related("counterparty", "bank_account", "payer_employee", "project")
        .order_by("scheduled_for", "due_date", "issue_date")
    )
    counts = company_dashboard_counts(profile, resources, missing_document_records, scheduled_records, today)
    fiscal_settings_obj = CompanyFiscalSettings.objects.filter(profile=profile).first() or CompanyFiscalSettings(profile=profile)
    fiscal_period_summary = company_tax_period_summary(profile, fiscal_settings_obj, year=year, month=month)
    recent_page_size = requested_page_size(request.query_params.get("page_size"), 5)
    recent_page = Paginator(
        profile.financial_records.select_related("counterparty", "document", "bank_account", "payer_employee", "project").order_by("-issue_date", "-created_at"),
        recent_page_size,
    ).get_page(request.query_params.get("recent_page", 1))
    return {
        "profile": company_profile_payload(profile, request, access),
        "needsSetup": False,
        "bankBalance": money(bank_balance),
        "serviceReceivables": (
            pending_service_summary(profile)
            if can_manage_records
            else None
        ),
        "period": {
            "year": year,
            "month": month,
            "start": date_value(period_start),
            "end": date_value(period_end),
            "label": f"{month:02d}/{year}",
        },
        "stats": [
            company_stat(translations.get("company_stat_bank_balance", "Bank balance"), bank_balance, "account_balance"),
            company_stat(translations.get("company_stat_month_income", "Month income"), income_total, "trending_up"),
            company_stat(translations.get("company_stat_month_expenses", "Month expenses"), expense_total, "trending_down"),
            company_stat(translations.get("company_stat_month_result", "Month result"), result_total, "monitoring"),
            company_stat(translations.get("company_stat_withholding", "Withholding tax"), period_totals["withholding"], "receipt_long"),
        ],
        "annualStats": [
            company_stat(
                translations.get("company_stat_year_income", "Year income"),
                annual_totals["income"],
                "trending_up",
                secondary_value=(annual_income_if_paid if annual_income_if_paid > annual_totals["income"] else None),
            ),
            company_stat(translations.get("company_stat_year_expenses", "Year expenses"), annual_totals["expenses"], "trending_down"),
            company_stat(translations.get("company_stat_year_result", "Year result"), annual_totals["income"] - annual_totals["expenses"], "monitoring"),
            company_stat(translations.get("company_stat_year_withholding", "Year withholding"), annual_totals["withholding"], "receipt_long"),
        ],
        "alerts": {
            "missingDocumentsCount": counts["missing_documents"],
            "missingDocumentRecords": [
                company_missing_document_record_payload(record)
                for record in missing_document_records[:5]
            ],
            "criticalObligations": [company_obligation_payload(item) for item in critical_obligations],
            "activityLateCount": counts["late_activities"],
            "activityDueCount": counts["due_activities"],
            "toReconcileCount": counts["unmatched_lines"],
            "scheduledRecordsCount": counts["scheduled_records"],
            "employeeBalances": [
                {
                    **entry, "total": money(entry["total"]),
                    "expenses": [
                        {**expense, "outstanding": money(expense["outstanding"]),
                         "url": f"/tracker/company/records/{expense['id']}/"}
                        for expense in entry["expenses"]
                    ],
                }
                for entry in employee_balances
            ],
        },
        "bankAccounts": [
            company_bank_account_payload(account)
            for account in bank_accounts
        ],
        "recentRecords": [company_record_payload(record) for record in recent_page],
        "recentRecordsPagination": company_list_pagination_payload(recent_page, recent_page_size),
        "scheduledRecords": [
            company_record_payload(record)
            for record in scheduled_records[:8]
        ],
        "upcomingObligations": [company_obligation_payload(item) for item in upcoming_obligations],
        "activityPreview": [
            company_activity_payload(activity)
            for activity in open_activities.order_by("due_date", "-created_at")[:6]
        ],
        "expenseBreakdown": build_expense_breakdown(period_paid, translations, total=expense_total),
        "fiscalSettings": {
            "mileageRatePerKm": serialized_value(fiscal_settings_obj.mileage_rate_per_km),
            "vatPeriodicity": profile.vat_periodicity,
            "language": language,
        },
        "fiscalPeriodSummary": fiscal_period_summary,
        "resources": [
            {
                **company_resource_meta(slug, config, translations),
                "count": counts[f"resource_{index}"],
                "url": f"/tracker/company/{slug}/",
            }
            for index, (slug, config) in enumerate(resources)
        ],
    }


def company_dashboard_summary_payload(request, profile):
    """Return only the data needed for the first company dashboard viewport."""
    from .company_services import (
        pending_service_actions, pending_service_summary, records_duplicating_service_invoices,
        unpaid_service_invoice_payloads,
    )

    _, translations = translations_for_language(getattr(request.user, "language", "en"))
    year, month, period_start, period_end = company_period_from_request(request)
    today = now().date()
    access = company_access_context(request.user, profile)
    can_manage_records = user_can_access_company_resource(request, profile, COMPANY_RESOURCE_CONFIG["records"], access)
    resources = [
        (slug, config) for slug, config in COMPANY_RESOURCE_CONFIG.items()
        if slug in {"records", "documents"} or user_can_access_company_resource(request, profile, config, access)
    ]
    bank_accounts = list(profile.bank_accounts.all())
    bank_balance = sum((account.current_balance for account in bank_accounts), ZERO)
    employee_balances = employee_reimbursement_balances(profile) if can_manage_records else []
    mileage_debts = pending_mileage_reimbursements(profile) if can_manage_records else []
    missing_document_records = company_missing_document_records(profile)
    payment_records = profile.financial_records.filter(
        record_type="tax", calculation_source="tax_obligation", calculation_source_id=OuterRef("pk"),
    ).exclude(payment_status="cancelled").order_by("-created_at").values("pk")[:1]
    critical_obligations = critical_company_obligations(profile, request.user, today).annotate(
        dashboard_payment_record_id=Subquery(payment_records),
    ).order_by("due_date")[:3]
    scheduled_records = profile.financial_records.filter(is_scheduled=True).exclude(
        calculation_source="mileage",
    ).exclude(payment_status__in=["paid", "cancelled"])
    counts = company_dashboard_counts(profile, resources, missing_document_records, scheduled_records, today)
    pending_records = profile.financial_records.filter(
        payment_status__in=["issued", "sent", "unpaid", "partial", "overdue"],
    ).select_related("counterparty", "document", "bank_account", "payer_employee", "project").order_by("due_date", "issue_date", "pk")
    pending_records = list(pending_records)
    service_invoices = unpaid_service_invoice_payloads(profile) if can_manage_records else []
    duplicated_record_ids = records_duplicating_service_invoices(pending_records, service_invoices)
    return {
        "profile": company_profile_payload(profile, request, access),
        "needsSetup": False,
        "bankBalance": money(bank_balance),
        "employeeReimbursementTotal": money(
            sum((entry["total"] for entry in employee_balances), ZERO)
            + sum((entry["outstanding"] for entry in mileage_debts if entry["outstanding"] is not None), ZERO)
        ),
        "employeeReimbursementUnknownCount": sum(1 for entry in mileage_debts if entry["outstanding"] is None),
        "serviceReceivables": pending_service_summary(profile) if can_manage_records else None,
        "serviceActions": pending_service_actions(profile, service_invoices) if can_manage_records else None,
        "mileageDebts": [
            {**entry, "outstanding": money(entry["outstanding"]) if entry["outstanding"] is not None else None, "url": f"/tracker/company/records/{entry['id']}/"}
            for entry in mileage_debts
        ],
        "period": {"year": year, "month": month, "start": date_value(period_start), "end": date_value(period_end), "label": f"{month:02d}/{year}"},
        "pendingIncomeRecords": [company_record_payload(record) for record in pending_records if record.record_type == "income" and record.pk not in duplicated_record_ids],
        "pendingPaymentRecords": [company_record_payload(record) for record in pending_records if record.record_type != "income"],
        "alerts": {
            "missingDocumentsCount": counts["missing_documents"],
            "missingDocumentRecords": [company_missing_document_record_payload(record) for record in missing_document_records[:5]],
            "criticalObligations": [company_obligation_payload(item) for item in critical_obligations],
            "activityLateCount": counts["late_activities"],
            "activityDueCount": counts["due_activities"],
            "toReconcileCount": counts["unmatched_lines"],
            "scheduledRecordsCount": counts["scheduled_records"],
            "employeeBalances": [
                {
                    **entry, "total": money(entry["total"]),
                    "expenses": [
                        {**expense, "outstanding": money(expense["outstanding"]), "url": f"/tracker/company/records/{expense['id']}/"}
                        for expense in entry["expenses"]
                    ],
                }
                for entry in employee_balances
            ],
        },
        "bankAccounts": [company_bank_account_payload(account) for account in bank_accounts],
        "resources": [
            {**company_resource_meta(slug, config, translations), "count": counts[f"resource_{index}"], "url": f"/tracker/company/{slug}/"}
            for index, (slug, config) in enumerate(resources)
        ],
    }


def reconciliation_line_payload(line):
    installment = None
    if line.matched_record and line.matched_settlement_index is not None:
        index = line.matched_settlement_index
        item = line.matched_record.settlement_history[index]
        movement = line.matched_record.settlement_movements.filter(settlement_index=index).first()
        installment = {"index": index, "date": item["date"], "amount": item["amount"], "movementId": movement.pk if movement else None}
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
        "matchedSettlement": installment,
        "allocations": [
            {
                "recordId": allocation.record_id,
                "description": str(allocation.record.description or ""),
                "amount": money(allocation.amount),
            }
            for allocation in line.allocations.select_related("record").all()
        ],
    }


def reconciliation_payload(request, profile, period_start=None, period_end=None):
    line_filter = {}
    if period_start:
        line_filter["transaction_date__gte"] = period_start
    if period_end:
        line_filter["transaction_date__lte"] = period_end
    lines = profile.bank_statement_lines.filter(**line_filter)
    unmatched_lines = (
        lines
        .filter(status="unmatched")
        .select_related("bank_account")
        .order_by("-transaction_date", "-imported_at")
    )
    matched_lines = (
        lines
        .filter(status="matched")
        .select_related("bank_account", "matched_record", "matched_record__counterparty", "matched_record__bank_account")
        .order_by("-matched_at")
    )
    return {
        "profile": company_profile_payload(profile, request),
        "bankAccounts": [
            company_bank_account_payload(account)
            for account in profile.bank_accounts.all()
        ],
        "unmatchedCount": lines.filter(status="unmatched").count(),
        "matchedCount": lines.filter(status="matched").count(),
        "ignoredCount": lines.filter(status="ignored").count(),
        "pendingRecords": [
            company_record_payload(record)
            for record in profile.financial_records.filter(
                Q(payment_status__in=["issued", "sent", "unpaid", "partial", "overdue"])
                | Q(payment_status="paid", bank_reconciled_at__isnull=True),
                settlement_parent__isnull=True,
            ).exclude(payer_employee__isnull=False)
            .exclude(bank_statement_lines__status="matched")
            .exclude(bank_statement_allocations__isnull=False)
            .distinct()
            .order_by("due_date", "issue_date")
        ],
        "lineRows": [
            {
                "line": reconciliation_line_payload(line),
                "candidates": [
                    {
                        "record": company_record_payload(candidate["record"]),
                        "score": candidate["score"],
                        "settlement": ({**candidate["settlement"], "movementId": candidate["settlement"]["movement_id"]} if candidate["settlement"] else None),
                    }
                    for candidate in bank_line_match_candidates(line, limit=100, period_start=period_start, period_end=period_end)
                ],
            }
            for line in unmatched_lines
        ],
        "matchedLines": [reconciliation_line_payload(line) for line in matched_lines],
    }


class QueryBackedRequest:
    def __init__(self, query):
        self.GET = query


def querydict_from_saved_view(saved_view):
    return QueryDict(saved_view_querystring(saved_view), mutable=True)


def resolved_expense_analysis_query(request, profile):
    query = request.query_params.copy()
    loaded_view_id = str(query.get("loaded_view") or "")
    selected_saved_view_id = query.get("saved_view")

    if selected_saved_view_id and str(selected_saved_view_id).isdigit():
        saved_view = profile.saved_views.filter(
            pk=selected_saved_view_id,
            target="expense_analysis",
        ).first()
        if saved_view:
            return querydict_from_saved_view(saved_view), str(saved_view.pk)

    if not query:
        default_view = profile.saved_views.filter(target="expense_analysis", is_default=True).first()
        if default_view:
            return querydict_from_saved_view(default_view), str(default_view.pk)

    return query, loaded_view_id


def analysis_choice(value, label):
    return {"value": str(value), "label": str(label)}


def company_expense_analysis_payload(request, profile):
    language, translations = translations_for_language(getattr(request.user, "language", "en"))
    query, loaded_view_id = resolved_expense_analysis_query(request, profile)
    query_request = QueryBackedRequest(query)
    start_date, end_date = get_company_analysis_period(query_request)
    outflow_types = ["expense", "payroll", "tax"]
    record_type_labels = dict(CompanyFinancialRecord.RECORD_TYPE_CHOICES)
    service_kind_labels = dict(
        configured_company_service_kind_choices(
            get_company_fiscal_settings(profile).service_kind_options,
        ),
    )
    payment_status_labels = dict(CompanyFinancialRecord.PAYMENT_STATUS_CHOICES)

    selected_record_types = [
        value for value in selected_query_values(query_request, "record_type")
        if value in outflow_types
    ] or outflow_types
    selected_categories = selected_query_values(query_request, "category")
    selected_cost_centers = selected_query_values(query_request, "cost_center")
    selected_service_kinds = [
        value for value in selected_query_values(query_request, "service_kind")
        if value in service_kind_labels
    ]
    selected_payment_statuses = [
        value for value in selected_query_values(query_request, "payment_status")
        if value in payment_status_labels
    ]
    selected_counterparty_ids = selected_query_ids(query_request, "counterparty")
    selected_employee_ids = selected_query_ids(query_request, "employee")
    excluded_ids = selected_excluded_ids(query_request)

    base_records = profile.financial_records.filter(record_type__in=outflow_types, settlement_parent__isnull=True)
    records = (
        base_records
        .filter(issue_date__range=[start_date, end_date], record_type__in=selected_record_types)
        .select_related("counterparty", "bank_account", "document")
        .order_by("-issue_date", "-created_at")
    )

    if selected_categories:
        records = records.filter(category__in=selected_categories)
    if selected_cost_centers:
        records = records.filter(cost_center__in=selected_cost_centers)
    if selected_service_kinds:
        records = records.filter(service_kind__in=selected_service_kinds)
    if selected_payment_statuses:
        records = records.filter(payment_status__in=selected_payment_statuses)
    if selected_counterparty_ids:
        records = records.filter(counterparty_id__in=selected_counterparty_ids)
    if selected_employee_ids:
        worker_record_ids = employee_financial_record_ids(profile, selected_employee_ids)
        records = records.filter(id__in=worker_record_ids) if worker_record_ids else records.none()

    record_list = list(records)
    record_ids = {record.pk for record in record_list}
    worker_by_record = company_record_worker_map(profile, record_ids)
    rows = []
    for record in record_list:
        amount = decimal_money(record.total_amount or ZERO)
        entity = str(record.counterparty.name) if record.counterparty else ""
        worker = worker_by_record.get(record.pk, "")
        rows.append({
            "id": record.pk,
            "url": f"/tracker/company/records/{record.pk}/",
            "date": date_value(record.issue_date),
            "description": str(record.description or ""),
            "recordType": record.record_type,
            "recordTypeLabel": record_type_labels.get(record.record_type, record.record_type),
            "category": str(record.category or ""),
            "costCenter": str(record.cost_center or ""),
            "serviceKind": record.service_kind,
            "serviceKindLabel": service_kind_labels.get(record.service_kind, record.service_kind),
            "entity": entity,
            "worker": worker,
            "paymentStatus": record.payment_status,
            "paymentStatusLabel": payment_status_labels.get(record.payment_status, record.payment_status),
            "amount": money_text(amount),
            "amountValue": f"{amount:.2f}",
            "excluded": record.pk in excluded_ids,
        })

    income_total = (
        profile.financial_records
        .filter(record_type="income", issue_date__range=[start_date, end_date], settlement_parent__isnull=True)
        .aggregate(total=coalesced_sum("total_amount"))["total"]
    )
    summary = build_expense_analysis_summary([
        {
            "excluded": row["excluded"],
            "amount_decimal": decimal_money(row["amountValue"]),
        }
        for row in rows
    ], income_total)
    grouping_rows = [
        {
            "excluded": row["excluded"],
            "amount_decimal": decimal_money(row["amountValue"]),
            "category": row["category"],
            "record_type_label": row["recordTypeLabel"],
            "entity": row["entity"],
            "worker": row["worker"],
        }
        for row in rows
    ]
    analysis_groups = {
        "category": analysis_group_rows(grouping_rows, "category", translations),
        "recordType": analysis_group_rows(grouping_rows, "record_type_label", translations),
        "entity": analysis_group_rows(grouping_rows, "entity", translations),
        "worker": analysis_group_rows(grouping_rows, "worker", translations),
    }

    return {
        "profile": company_profile_payload(profile, request),
        "language": language,
        "period": {
            "startDate": start_date.isoformat(),
            "endDate": end_date.isoformat(),
        },
        "rows": rows,
        "summary": summary,
        "analysisGroups": analysis_groups,
        "choices": {
            "recordTypes": [
                analysis_choice(value, record_type_labels[value])
                for value in outflow_types
            ],
            "categories": [
                analysis_choice(value, value)
                for value in base_records.exclude(category="").values_list("category", flat=True).distinct().order_by("category")
            ],
            "costCenters": [
                analysis_choice(value, value)
                for value in base_records.exclude(cost_center="").values_list("cost_center", flat=True).distinct().order_by("cost_center")
            ],
            "serviceKinds": [
                analysis_choice(value, label)
                for value, label in service_kind_labels.items()
            ],
            "paymentStatuses": [
                analysis_choice(value, label)
                for value, label in CompanyFinancialRecord.PAYMENT_STATUS_CHOICES
            ],
            "counterparties": [
                analysis_choice(counterparty.pk, counterparty.name)
                for counterparty in profile.counterparties.all()
            ],
            "employees": [
                analysis_choice(employee.pk, employee.name)
                for employee in profile.employees.all()
            ],
        },
        "filters": {
            "recordTypes": selected_record_types,
            "categories": selected_categories,
            "costCenters": selected_cost_centers,
            "serviceKinds": selected_service_kinds,
            "paymentStatuses": selected_payment_statuses,
            "counterparties": [str(value) for value in selected_counterparty_ids],
            "employees": [str(value) for value in selected_employee_ids],
            "excludedIds": [str(value) for value in sorted(excluded_ids)],
            "loadedSavedViewId": loaded_view_id,
        },
        "savedViews": [
            {
                "id": saved_view.pk,
                "name": saved_view.name,
                "isDefault": saved_view.is_default,
                "dateRangeMode": saved_view.date_range_mode,
            }
            for saved_view in profile.saved_views.filter(target="expense_analysis")
        ],
    }


def data_values(data, key):
    if hasattr(data, "getlist"):
        return data.getlist(key)
    value = data.get(key)
    if isinstance(value, list):
        return value
    if value in (None, False):
        return []
    return [value]


def compact_analysis_params_from_data(data):
    ignored = {"saved_view_name", "date_range_mode", "is_default", "__checkbox"}
    params = {}
    for key in data.keys():
        if key in ignored:
            continue
        values = [str(value).strip() for value in data_values(data, key) if str(value).strip()]
        if values:
            params[key] = values
    return params


class CompanySelectView(APIView):
    def post(self, request):
        profile_id = request.data.get("profileId")
        if not str(profile_id).isdigit():
            return Response({"detail": "Invalid company."}, status=status.HTTP_400_BAD_REQUEST)
        profile = CompanyProfile.objects.filter(
            Q(owner=request.user) | Q(memberships__user=request.user, memberships__is_active=True),
            pk=profile_id,
        ).first()
        if not profile:
            return Response({"detail": "Company not available."}, status=status.HTTP_404_NOT_FOUND)
        request.session["active_company_id"] = profile.pk
        return Response({"companyAccess": company_access(request)})


class CompanyOverviewView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request)
        if profile is None:
            return Response({
                "profile": None,
                "needsSetup": True,
                "resources": [],
            })
        if request.query_params.get("summary") == "1":
            return Response(company_dashboard_summary_payload(request, profile))
        return Response(company_dashboard_payload(request, profile))


class CompanyObligationAlertDismissView(APIView):
    class Input(serializers.Serializer):
        due_date = serializers.DateField()

    def post(self, request, pk):
        profile = get_user_company_profile(request)
        if profile is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = self.Input(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            dismiss_company_obligation_alert(profile, request.user, pk, serializer.validated_data["due_date"])
        except ValidationError:
            _, translations = translations_for_language(getattr(request.user, "language", "en"))
            return Response({"detail": translations.get("company_dismiss_deadline_error", "Unable to dismiss this alert. Refresh the page and try again.")}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyActivitiesView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request)
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        return Response(company_activities_payload(request, profile))

    def post(self, request):
        profile = get_user_company_profile(request)
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        access = company_access_context(request.user, profile)
        if not (access.get("is_owner") or access.get("can_manage_records")):
            return Response({"detail": "You do not have permission to update company activities."}, status=status.HTTP_403_FORBIDDEN)

        activity_id = request.data.get("activity_id") or ""
        activity = profile.activities.filter(pk=activity_id).select_related("assigned_to").first() if str(activity_id).isdigit() else None
        if activity is None:
            return Response({"detail": "Activity not available."}, status=status.HTTP_404_NOT_FOUND)

        action = request.data.get("action") or ""
        if action == "done":
            activity.status = "done"
            activity.completed_at = now()
            activity.save(update_fields=["status", "completed_at"])
        elif action == "cancel":
            activity.status = "cancelled"
            activity.save(update_fields=["status"])
        elif action == "snooze":
            activity.due_date = now().date() + timedelta(days=7)
            activity.save(update_fields=["due_date"])
        else:
            return Response({"detail": "Unknown activity action."}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"activity": company_activity_payload(activity)})


class CompanyExpenseAnalysisView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_view_reports")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        return Response(company_expense_analysis_payload(request, profile))

    def post(self, request):
        profile = get_user_company_profile(request, "can_view_reports")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))

        view_name = (request.data.get("saved_view_name") or "").strip()
        query_params = compact_analysis_params_from_data(request.data)
        is_default = split_post_bool(request.data, "is_default", False)
        if not view_name:
            return Response({"detail": translations["company_saved_view_name_required"]}, status=status.HTTP_400_BAD_REQUEST)
        if not query_params:
            return Response({"detail": translations["company_saved_view_filters_required"]}, status=status.HTTP_400_BAD_REQUEST)

        saved_view, _created = CompanySavedView.objects.update_or_create(
            profile=profile,
            target="expense_analysis",
            name=view_name,
            defaults={
                "owner": request.user,
                "query_params": query_params,
                "date_range_mode": request.data.get("date_range_mode") or "custom",
                "is_default": is_default,
            },
        )
        if is_default:
            profile.saved_views.filter(target="expense_analysis", is_default=True).exclude(pk=saved_view.pk).update(is_default=False)
        return Response({
            "id": saved_view.pk,
            "name": saved_view.name,
            "isDefault": saved_view.is_default,
            "dateRangeMode": saved_view.date_range_mode,
            "detail": translations["company_saved_view_saved"],
        }, status=status.HTTP_201_CREATED)


class CompanyExpenseAnalysisSavedViewDeleteView(APIView):
    def delete(self, request, pk):
        profile = get_user_company_profile(request, "can_view_reports")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        deleted_count, _deleted = profile.saved_views.filter(pk=pk, target="expense_analysis").delete()
        if not deleted_count:
            return Response({"detail": "Saved view not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyReceiptScanView(APIView):
    def get_profile(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return None, Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        if not company_access_context(request.user, profile)["can_manage_documents"]:
            return None, Response({"detail": "Permission to manage documents is required to scan a receipt."}, status=status.HTTP_403_FORBIDDEN)
        if not user_can_access_company_resource(request, profile, COMPANY_RESOURCE_CONFIG["records"]):
            return None, Response({"detail": "You do not have permission to create company records."}, status=status.HTTP_403_FORBIDDEN)
        return profile, None

    def get(self, request):
        profile, error = self.get_profile(request)
        if error is not None:
            return error
        return Response({
            "accounts": [{"code": str(account.pk), "label": str(account.label)} for account in profile.bank_accounts.all()],
            "employees": [{"code": str(employee.pk), "label": str(employee.name)} for employee in profile.employees.all()],
        })

    def post(self, request):
        profile, error = self.get_profile(request)
        if error is not None:
            return error

        language, translations = translations_for_language(getattr(request.user, "language", "en"))
        qr_payload = (request.data.get("qr_payload") or "").strip()
        receipt_photo = request.FILES.get("receipt_photo")
        source_url = str(request.data.get("source_url") or "").strip()
        creation_mode = request.data.get("creation_mode") or "document_and_record"
        if creation_mode not in {"document_only", "document_and_record"}:
            return Response({"detail": "Invalid QR creation mode."}, status=status.HTTP_400_BAD_REQUEST)
        invoice_direction = request.data.get("invoice_direction") or "received"
        if invoice_direction not in {"received", "issued"}:
            return Response({"detail": "Invalid invoice direction."}, status=status.HTTP_400_BAD_REQUEST)
        if not qr_payload:
            return Response({
                "detail": translations.get("company_qr_payload_required", "Paste or scan a fiscal QR payload first."),
                "errors": {"qr_payload": [translations.get("company_qr_payload_required", "Paste or scan a fiscal QR payload first.")]},
            }, status=status.HTTP_400_BAD_REQUEST)
        if bool(receipt_photo) == bool(source_url):
            attachment_error = translations.get(
                "company_qr_attachment_choose_one" if receipt_photo or source_url else "company_qr_attachment_required",
                "Choose exactly one document link or file." if receipt_photo or source_url else "Attach a document link or file.",
            )
            return Response({
                "detail": attachment_error,
                "errors": {"source_url": [attachment_error]},
            }, status=status.HTTP_400_BAD_REQUEST)
        if source_url:
            try:
                URLValidator(schemes=["http", "https"])(source_url)
            except ValidationError:
                attachment_error = translations.get("company_qr_attachment_invalid", "Enter a valid http or https document link.")
                return Response({
                    "detail": attachment_error,
                    "errors": {"source_url": [attachment_error]},
                }, status=status.HTTP_400_BAD_REQUEST)

        try:
            parsed_qr = parse_portuguese_fiscal_qr(qr_payload)
        except ValueError:
            return Response({
                "detail": "The QR payload could not be read as a Portuguese fiscal invoice QR code.",
                "errors": {"qr_payload": ["Invalid fiscal QR payload."]},
            }, status=status.HTTP_400_BAD_REQUEST)

        if invoice_issued_by_company(parsed_qr.issuer_nif, profile.nipc):
            invoice_direction = "issued"
        issue_date = parsed_qr.issue_date or date.today()
        issued_payment_status = (request.data.get("payment_status") or "unpaid").strip()
        if issued_payment_status not in {"paid", "unpaid"}:
            return Response({"detail": "Invalid payment status for an issued invoice."}, status=status.HTTP_400_BAD_REQUEST)
        due_date_raw = (request.data.get("due_date") or "").strip()
        due_date = parse_date(due_date_raw) if due_date_raw else None
        if due_date_raw and due_date is None:
            return Response({"detail": "Enter a valid invoice due date."}, status=status.HTTP_400_BAD_REQUEST)
        if due_date and due_date < issue_date:
            return Response({"detail": "The due date cannot be before the invoice date."}, status=status.HTTP_400_BAD_REQUEST)
        payment_date_raw = (request.data.get("payment_date") or "").strip()
        payment_date = parse_date(payment_date_raw) if payment_date_raw else None
        if payment_date_raw and payment_date is None:
            return Response({"detail": "Enter a valid payment date."}, status=status.HTTP_400_BAD_REQUEST)
        if payment_date and payment_date < issue_date:
            return Response({"detail": "The payment date cannot be before the invoice date."}, status=status.HTTP_400_BAD_REQUEST)
        project_id = str(request.data.get("project") or "").strip()
        project = profile.projects.filter(pk=project_id).first() if project_id.isdigit() else None
        if project_id and project is None:
            return Response({"detail": "Project not available for this company."}, status=status.HTTP_400_BAD_REQUEST)
        employee_id = str(request.data.get("payer_employee") or "")
        account_id = str(request.data.get("bank_account") or "")
        employee = profile.employees.filter(pk=employee_id).first() if employee_id.isdigit() else None
        account = profile.bank_accounts.filter(pk=account_id).first() if account_id.isdigit() else None
        if employee and invoice_direction == "issued":
            return Response({"detail": translations.get("company_qr_issued_employee_invalid", "Select a company account, not an employee, for an issued invoice.")}, status=status.HTTP_400_BAD_REQUEST)
        if (employee_id and employee is None) or (account_id and account is None) or (employee and account):
            return Response({"detail": "Select either a company account or an employee from this company."}, status=status.HTTP_400_BAD_REQUEST)
        with db_transaction.atomic():
            issued = invoice_direction == "issued"
            counterparty_nif = parsed_qr.buyer_nif if issued else parsed_qr.issuer_nif
            counterparty = find_company_counterparty_by_nif(profile, counterparty_nif)
            if counterparty is None and counterparty_nif and creation_mode == "document_and_record":
                counterparty = CompanyCounterparty.objects.create(
                    profile=profile,
                    kind="customer" if issued else "supplier",
                    name=translations.get("company_qr_customer_name", "Customer NIF {nif}").format(nif=counterparty_nif) if issued else translations.get("company_qr_supplier_name", "Supplier NIF {nif}").format(nif=counterparty_nif),
                    nif=counterparty_nif,
                )

            invoice_reference = (
                parsed_qr.invoice_number
                or parsed_qr.atcud
                or parsed_qr.issuer_nif
                or issue_date.isoformat()
            )
            qr_payment_details = "; ".join(filter(None, [
                f"{translations.get('company_qr_atcud', 'ATCUD')}: {parsed_qr.atcud}" if parsed_qr.atcud else "",
                f"{translations.get('company_qr_payment_method_code', 'Payment method code')}: {parsed_qr.payment_method_code}" if parsed_qr.payment_method_code else "",
                f"{translations.get('company_qr_payment_iban', 'Payment IBAN')}: {parsed_qr.payment_iban}" if parsed_qr.payment_iban else "",
                f"{translations.get('company_qr_payment_amount', 'Payment amount indicated in QR')}: {parsed_qr.payment_amount}" if parsed_qr.payment_amount else "",
                f"{translations.get('company_qr_document_type', 'Document type / status')}: {parsed_qr.document_type}/{parsed_qr.document_status}" if parsed_qr.document_type or parsed_qr.document_status else "",
            ]))
            category = translations.get("company_qr_category_issued_invoice", "Issued invoice") if issued else translations.get("company_qr_category_received_invoice", "Received invoice")
            document = CompanyDocument.objects.create(
                profile=profile,
                uploaded_by=request.user,
                title=translations.get("company_qr_issued_description", "Issued invoice {number}").format(number=invoice_reference) if issued else translations.get("company_qr_document_title", "Invoice {number}").format(number=invoice_reference),
                file=receipt_photo,
                source_url=source_url,
                document_type="issued_invoice" if issued else "received_invoice",
                category=category,
                counterparty=counterparty,
                project=project,
                issue_date=issue_date,
                invoice_number=parsed_qr.invoice_number,
                extracted_supplier_nif=parsed_qr.issuer_nif,
                extracted_total=parsed_qr.total_amount,
                extracted_base_amount=parsed_qr.amount_without_vat,
                extracted_vat_amount=parsed_qr.vat_amount,
                extracted_withholding_amount=parsed_qr.withholding_amount,
                status="to_review",
                accounting_status="to_review",
                notes=" ".join(filter(None, [
                    translations.get("company_qr_document_note", "Created from fiscal QR scan."),
                    qr_payment_details,
                ])),
            )
            if creation_mode == "document_only":
                return Response({
                    "record": None,
                    "document": company_document_payload(document),
                    "language": language,
                    "nextUrl": f"/tracker/company/documents/{document.pk}/",
                }, status=status.HTTP_201_CREATED)
            fiscal_settings = get_company_fiscal_settings(profile)
            fiscal_breakdown = calculate_transaction_breakdown(
                record_type="income" if issued else "expense",
                amount_without_vat=parsed_qr.amount_without_vat,
                vat_rate=parsed_qr.vat_rate,
                withholding_rate=infer_vat_rate(parsed_qr.amount_without_vat, parsed_qr.withholding_amount),
                withholding_amount=parsed_qr.withholding_amount,
                vat_treatment=infer_vat_treatment(parsed_qr.vat_rate, "operational"),
                service_kind="operational",
                settings=fiscal_settings,
            )
            record = CompanyFinancialRecord(
                profile=profile,
                created_by=request.user,
                project=project,
                record_type="income" if issued else "expense",
                description=translations.get("company_qr_issued_description", "Issued invoice {number}").format(number=invoice_reference) if issued else translations.get("company_qr_record_description", "Invoice {number}").format(number=invoice_reference),
                counterparty=counterparty,
                issue_date=issue_date,
                due_date=due_date if issued else issue_date,
                payment_date=(payment_date or localdate()) if issued and issued_payment_status == "paid" else issue_date if not issued else None,
                amount_without_vat=parsed_qr.amount_without_vat,
                vat_amount=parsed_qr.vat_amount,
                withholding_amount=parsed_qr.withholding_amount,
                total_amount=parsed_qr.total_amount - parsed_qr.withholding_amount,
                category=category,
                cost_center=project.cost_center.name if project else "",
                service_kind="operational",
                is_medical_act=False,
                vat_treatment=infer_vat_treatment(parsed_qr.vat_rate, "operational"),
                invoice_number=parsed_qr.invoice_number,
                series=qr_invoice_series(parsed_qr.invoice_number),
                payment_method=qr_payment_method_label(translations, parsed_qr.payment_method_code),
                payer_employee=employee,
                bank_account=account,
                document=document,
                payment_status=issued_payment_status if issued else "paid",
                accounting_status="to_review",
                calculation_source="qr_invoice",
                fiscal_breakdown=fiscal_breakdown,
                notes=" ".join(filter(None, [translations.get(
                    "company_qr_record_note",
                    "Supplier NIF: {supplier_nif}; Buyer NIF: {buyer_nif}; ATCUD: {atcud}; Payment IBAN: {payment_iban}.",
                ).format(
                    supplier_nif=parsed_qr.issuer_nif or "-",
                    buyer_nif=parsed_qr.buyer_nif or "-",
                    atcud=parsed_qr.atcud or "-",
                    payment_iban=parsed_qr.payment_iban or "-",
                ), qr_payment_details])),
            )
            save_manual_expense(record, creating=True)
            sync_company_fiscal_obligations(profile, fiscal_settings, issue_date.year, issue_date.month)

        return Response({
            "record": company_record_payload(record),
            "document": company_document_payload(document),
            "language": language,
            "nextUrl": f"/tracker/company/records/{record.pk}/",
        }, status=status.HTTP_201_CREATED)


def _reconciliation_ids(value):
    values = value if isinstance(value, list) else [value]
    return list(dict.fromkeys(int(item) for item in values if str(item).isdigit()))


def reconcile_company_selection(profile, line_ids, record_ids, actor, allow_partial=False):
    with db_transaction.atomic():
        lines = list(
            profile.bank_statement_lines.select_for_update(of=("self",))
            .filter(pk__in=line_ids)
            .select_related("bank_account")
            .order_by("transaction_date", "pk")
        )
        records = list(
            profile.financial_records.select_for_update(of=("self",))
            .filter(pk__in=record_ids, settlement_parent__isnull=True)
            .select_related("bank_account")
        )
        if len(lines) != len(set(line_ids)) or len(records) != len(set(record_ids)):
            raise ValidationError("Uma das linhas bancárias ou movimentos deixou de estar disponível.")
        if not lines or not records or any(line.status != "unmatched" for line in lines):
            raise ValidationError("Selecione linhas bancárias por reconciliar.")
        line_total = sum((bank_line_abs_amount(line) for line in lines), ZERO)
        expected_inflow = records[0].record_type == "income"
        if any((line.amount > ZERO) != expected_inflow for line in lines):
            raise ValidationError("O sentido das linhas bancárias não corresponde aos movimentos.")
        for record in records:
            if record.payment_status == "cancelled" or record.payer_employee_id:
                raise ValidationError("Um dos movimentos não pode ser reconciliado.")
            if expected_inflow != (record.record_type == "income"):
                raise ValidationError("Todos os movimentos selecionados devem ter o mesmo sentido das linhas.")
            already_reconciled = (
                record.bank_statement_lines.filter(status="matched").exists()
                or record.bank_statement_allocations.exists()
            )
            if already_reconciled and record.payment_status != "partial":
                raise ValidationError("Um dos movimentos já está reconciliado.")

        outstanding = []
        for record in records:
            remaining = (
                record.settlement_remaining
                if record.settlement_remaining is not None
                else record.total_amount
            )
            if remaining <= ZERO:
                raise ValidationError("Um dos movimentos não tem saldo em falta.")
            outstanding.append((record, decimal_money(remaining)))

        record_total = sum((amount for _record, amount in outstanding), ZERO)
        partial = allow_partial and len(records) == 1 and line_total < record_total
        if line_total != record_total and not partial:
            raise ValidationError("O total das linhas bancárias deve corresponder ao total dos movimentos selecionados.")

        targets = [(record, line_total if partial else amount) for record, amount in outstanding]
        line_capacity = {line.pk: bank_line_abs_amount(line) for line in lines}
        allocation_rows = []
        for record, target in targets:
            remaining = target
            for line in lines:
                amount = min(remaining, line_capacity[line.pk])
                if amount > ZERO:
                    allocation_rows.append(CompanyBankStatementAllocation(line=line, record=record, amount=amount))
                    line_capacity[line.pk] -= amount
                    remaining -= amount
                if remaining == ZERO:
                    break
            if remaining != ZERO:
                raise ValidationError("Não foi possível distribuir os valores selecionados.")
        CompanyBankStatementAllocation.objects.bulk_create(allocation_rows)

        payment_date = max(line.transaction_date for line in lines)
        for record, matched_amount in targets:
            allocated_lines = [
                line for line in lines if line.allocations.filter(record=record).exists()
            ]
            allocated_account_ids = {line.bank_account_id for line in allocated_lines if line.bank_account_id}
            if len(allocated_account_ids) > 1:
                raise ValidationError("Um movimento não pode ser reconciliado com linhas de contas bancárias diferentes.")
            if line_account_id := next(iter(allocated_account_ids), None):
                if record.bank_account_id and record.bank_account_id != line_account_id:
                    raise ValidationError("A conta bancária não corresponde ao movimento.")
                record.bank_account = profile.bank_accounts.get(pk=line_account_id)
            record.bank_reconciled_at = now()
            tracked_settlement = partial or bool(record.settlement_history) or record.payment_status == "partial"
            if tracked_settlement:
                account = record.bank_account or next((line.bank_account for line in lines if line.bank_account_id), None)
                if account is None:
                    raise ValidationError("Associe uma conta bancária para registar a parcela.")
                if record.settlement_remaining is None:
                    record.previously_settled_amount = record.total_amount - record_total
                record.settlement_history = [
                    *record.settlement_history,
                    {
                        "amount": str(matched_amount),
                        "date": payment_date.isoformat(),
                        "bank_account_id": account.pk,
                        "created_by_id": actor.pk,
                    },
                ]
                record.settlement_remaining = record_total - matched_amount
                create_settlement_movement(
                    record, index=len(record.settlement_history) - 1, amount=matched_amount,
                    payment_date=payment_date, bank_account=account, created_by=actor,
                )
                record.payment_status = "partial" if record.settlement_remaining > ZERO else "paid"
                record.payment_date = payment_date
                record.balance_managed = True
                record.balance_account = account
                delta = matched_amount if record.record_type == "income" else -matched_amount
                record.balance_amount += delta
                account.current_balance += delta
                account.save(update_fields=["current_balance"])
                record.save()
                if record.payment_status == "partial":
                    record.bank_reconciled_at = None
                    record.save(update_fields=["bank_reconciled_at"])
            else:
                if record.payment_status != "paid":
                    record.payment_status = "paid"
                    record.payment_date = payment_date
                record.save()
                sync_manual_expense_balance(record)
                if record.settlement_history and record.settlement_remaining == ZERO:
                    record.payment_status = "paid"
                    record.settlement_remaining = ZERO
                    record.save(update_fields=["payment_status", "settlement_remaining", "updated_at"])
            if record.calculation_source == "qr_invoice":
                sync_qr_withholding(record)
                sync_company_fiscal_obligations(
                    profile, get_company_fiscal_settings(profile), payment_date.year, payment_date.month,
                )

        for line in lines:
            line.matched_record = line.allocations.select_related("record").order_by("pk").first().record
            line.status = "matched"
            line.matched_at = now()
            line.save(update_fields=["matched_record", "status", "matched_at"])
    return lines, records


class CompanyBankReconciliationView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        raw_start = request.query_params.get("start") or ""
        raw_end = request.query_params.get("end") or ""
        try:
            period_start = parse_date(raw_start) if raw_start else None
            period_end = parse_date(raw_end) if raw_end else None
        except ValueError:
            return Response({"detail": "Invalid reconciliation period."}, status=status.HTTP_400_BAD_REQUEST)
        if (raw_start and not period_start) or (raw_end and not period_end) or (period_start and period_end and period_start > period_end):
            return Response({"detail": "Invalid reconciliation period."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(reconciliation_payload(request, profile, period_start, period_end))

    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))

        action = request.data.get("action") or "import"
        if action == "import":
            form = CompanyBankStatementImportForm(request.data, request.FILES, profile=profile)
            if not form.is_valid():
                return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
            bank_account = form.cleaned_data.get("bank_account")
            created_count = 0
            skipped_count = 0
            try:
                parsed_rows = list(parse_bank_statement_file(form.cleaned_data["statement_file"]))
            except (OSError, UnicodeDecodeError, ValueError):
                parsed_rows = None
            if parsed_rows is None:
                return Response({"detail": translations["company_bank_import_invalid"]}, status=status.HTTP_400_BAD_REQUEST)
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
            payload["message"] = translations["company_bank_import_done"].format(
                count=created_count,
                created=created_count,
                skipped=skipped_count,
            )
            return Response(payload, status=status.HTTP_201_CREATED)

        line_ids = _reconciliation_ids(request.data.get("line_ids") or [])
        grouped_record_ids = _reconciliation_ids(request.data.get("record_ids") or [])
        if action == "match" and (line_ids or grouped_record_ids):
            try:
                reconcile_company_selection(
                    profile, line_ids, grouped_record_ids, request.user,
                    allow_partial=bool(request.data.get("allow_partial")),
                )
            except ValidationError as error:
                return Response({"detail": "; ".join(error.messages)}, status=status.HTTP_400_BAD_REQUEST)
            return Response(reconciliation_payload(request, profile))

        line_id = request.data.get("line_id") or (line_ids[0] if line_ids else "")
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
            if record.settlement_parent_id:
                return Response({"detail": "Selecione esta parcela através do movimento original."}, status=status.HTTP_400_BAD_REQUEST)
            if record.settlement_history:
                try:
                    match_bank_line_installment(profile, line.pk, record.pk, request.data.get("settlement_index"))
                except ValidationError as error:
                    return Response({"detail": "; ".join(error.messages)}, status=status.HTTP_400_BAD_REQUEST)
                return Response(reconciliation_payload(request, profile))
            if request.data.get("settlement_index") not in (None, ""):
                return Response({"detail": "Este movimento não tem a parcela selecionada."}, status=status.HTTP_400_BAD_REQUEST)
            if record.payer_employee_id:
                return Response({"detail": "An employee-paid expense cannot be matched to a company bank payment."}, status=status.HTTP_400_BAD_REQUEST)
            if record.calculation_source == "employee_reimbursement_correction":
                return Response({"detail": "A bookkeeping correction is not a bank transaction."}, status=status.HTTP_400_BAD_REQUEST)
            if record.calculation_source in {"employee_reimbursement", "employee_reimbursement_correction"} and line.bank_account_id and line.bank_account_id != record.bank_account_id:
                return Response({"detail": "The bank line must belong to the reimbursement account."}, status=status.HTTP_400_BAD_REQUEST)
            if record.calculation_source == "employee_reimbursement" and line.amount >= 0:
                return Response({"detail": "The bank line direction does not match the reimbursement."}, status=status.HTTP_400_BAD_REQUEST)
            if decimal_money(record.total_amount) != bank_line_abs_amount(line):
                return Response({"detail": "The selected record amount does not match the bank line."}, status=status.HTTP_400_BAD_REQUEST)
            with db_transaction.atomic():
                record = profile.financial_records.select_for_update().filter(pk=record.pk).first()
                if record is None:
                    return Response({"detail": "Record not available."}, status=status.HTTP_404_NOT_FOUND)
                line = profile.bank_statement_lines.select_for_update().get(pk=line.pk)
                if record.settlement_history:
                    return Response({"detail": "O movimento foi alterado; selecione uma parcela."}, status=status.HTTP_400_BAD_REQUEST)
                if line.status != "unmatched" or record.bank_statement_lines.filter(status="matched").exists():
                    return Response({"detail": "The bank line or movement is already matched."}, status=status.HTTP_400_BAD_REQUEST)
                if record.payment_status == "cancelled" or decimal_money(record.total_amount) != bank_line_abs_amount(line):
                    return Response({"detail": "The movement is cancelled or its amount no longer matches."}, status=status.HTTP_400_BAD_REQUEST)
                if (line.amount > 0) != (record.record_type == "income"):
                    return Response({"detail": "The bank line direction does not match the movement."}, status=status.HTTP_400_BAD_REQUEST)
                if line.amount < 0 and record.record_type not in {"expense", "payroll", "tax"} and record.calculation_source != "employee_reimbursement":
                    return Response({"detail": "This movement cannot be matched to an outgoing bank line."}, status=status.HTTP_400_BAD_REQUEST)
                if record.bank_account_id and line.bank_account_id and record.bank_account_id != line.bank_account_id:
                    return Response({"detail": "The bank line must belong to the movement account."}, status=status.HTTP_400_BAD_REQUEST)
                if record.payer_employee_id or record.calculation_source == "employee_reimbursement_correction":
                    return Response({"detail": "This record cannot be matched to a bank line."}, status=status.HTTP_400_BAD_REQUEST)
                if record.balance_managed and record.bank_account_id and line.bank_account_id and record.bank_account_id != line.bank_account_id:
                    return Response({"detail": "The bank line must belong to the expense account."}, status=status.HTTP_400_BAD_REQUEST)
                if record.balance_managed and record.bank_statement_lines.filter(status="matched").exclude(pk=line.pk).exists():
                    return Response({"detail": "This expense is already matched to a bank line."}, status=status.HTTP_400_BAD_REQUEST)
                update_fields = ["bank_reconciled_at"]
                record.bank_reconciled_at = now()
                if line.bank_account_id and not record.bank_account_id:
                    record.bank_account = line.bank_account
                    update_fields.append("bank_account")
                if record.payment_status not in {"paid", "cancelled"}:
                    record.payment_status = "paid"
                    record.payment_date = line.transaction_date
                    update_fields.extend(["payment_status", "payment_date"])
                record.save(update_fields=update_fields)
                sync_manual_expense_balance(record)
                if record.calculation_source == "qr_invoice":
                    sync_qr_withholding(record)
                    paid_on = record.payment_date or record.issue_date
                    sync_company_fiscal_obligations(profile, get_company_fiscal_settings(profile), paid_on.year, paid_on.month)
                line.matched_record = record
                line.status = "matched"
                line.matched_at = record.bank_reconciled_at
                line.save(update_fields=["matched_record", "status", "matched_at"])
        elif action == "unmatch":
            with db_transaction.atomic():
                record_id = line.matched_record_id
                record = profile.financial_records.select_for_update().filter(pk=record_id).first() if record_id else None
                line = profile.bank_statement_lines.select_for_update().get(pk=line.pk)
                allocated_records = list(profile.financial_records.filter(bank_statement_allocations__line=line).distinct())
                if line.status != "matched" or line.matched_record_id != record_id:
                    return Response({"detail": "The bank line is not matched or has changed."}, status=status.HTTP_400_BAD_REQUEST)
                line.matched_record = None
                was_installment = line.matched_settlement_index is not None
                line.matched_settlement_index = None
                line.status = "unmatched"
                line.matched_at = None
                line.save(update_fields=["matched_record", "matched_settlement_index", "status", "matched_at"])
                if record and (was_installment or not record.bank_statement_lines.filter(status="matched").exists()):
                    record.bank_reconciled_at = None
                    record.save(update_fields=["bank_reconciled_at"])
                line.allocations.all().delete()
                for allocated_record in allocated_records:
                    if not allocated_record.bank_statement_allocations.exists():
                        allocated_record.bank_reconciled_at = None
                        allocated_record.save(update_fields=["bank_reconciled_at"])
        elif action == "create":
            if line.status != "unmatched":
                return Response({"detail": "Only unmatched bank lines can create a movement."}, status=status.HTTP_400_BAD_REQUEST)
            description = str(request.data.get("description") or line.label).strip()[:220]
            category = str(request.data.get("category") or "Uncategorised").strip()[:80]
            record = CompanyFinancialRecord.objects.create(
                profile=profile,
                created_by=request.user,
                record_type="income" if line.amount > ZERO else "expense",
                description=description,
                issue_date=line.transaction_date,
                payment_date=line.transaction_date,
                amount_without_vat=bank_line_abs_amount(line),
                total_amount=bank_line_abs_amount(line),
                category=category,
                bank_account=line.bank_account,
                payment_status="paid",
                calculation_source="bank_statement",
            )
            try:
                reconcile_company_selection(profile, [line.pk], [record.pk], request.user)
            except ValidationError as error:
                record.delete()
                return Response({"detail": "; ".join(error.messages)}, status=status.HTTP_400_BAD_REQUEST)
            return Response(reconciliation_payload(request, profile), status=status.HTTP_201_CREATED)
        elif action == "ignore":
            with db_transaction.atomic():
                line = profile.bank_statement_lines.select_for_update().get(pk=line.pk)
                if line.status != "unmatched":
                    return Response({"detail": "Only unmatched bank lines can be ignored."}, status=status.HTTP_400_BAD_REQUEST)
                line.matched_record = None
                line.matched_settlement_index = None
                line.status = "ignored"
                line.matched_at = None
                line.save(update_fields=["matched_record", "matched_settlement_index", "status", "matched_at"])
        else:
            return Response({"detail": "Unknown reconciliation action."}, status=status.HTTP_400_BAD_REQUEST)

        return Response(reconciliation_payload(request, profile))


class CompanyIncomePaymentInput(serializers.Serializer):
    payment_date = serializers.DateField()
    bank_account = serializers.IntegerField(required=False, allow_null=True)
    settlement_amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    remaining_before_payment = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    partial_payment = serializers.BooleanField(required=False, default=False)

    def validate_payment_date(self, value):
        if value > localdate():
            raise serializers.ValidationError("A data de pagamento ou recebimento não pode ser futura.")
        return value


def settle_company_record(profile, record, user, data):
    """Register a full or partial payment/receipt on a company financial record."""
    payment_date = data["payment_date"]
    if not company_record_can_mark_paid(record):
        raise ValidationError("Este movimento não pode ser pago a partir desta página.")
    requested_account = data.get("bank_account")
    bank_account = profile.bank_accounts.filter(pk=requested_account).first() if requested_account else record.bank_account
    if requested_account and bank_account is None:
        raise ValidationError("A conta bancária não pertence a esta empresa.")
    if bank_account is None and not record.payer_employee_id:
        available_accounts = list(profile.bank_accounts.order_by("-is_default", "pk")[:2])
        if len(available_accounts) == 1 or (available_accounts and available_accounts[0].is_default):
            bank_account = available_accounts[0]
    if bank_account is None and not record.payer_employee_id:
        raise ValidationError("Associe uma conta bancária ao movimento ou defina uma conta predefinida.")
    if bank_account and bank_account.profile_id != profile.pk:
        raise ValidationError("A conta bancária não pertence a esta empresa.")
    with db_transaction.atomic():
        partial_payment = data["partial_payment"]
        amount = data.get("settlement_amount")
        if record.payer_employee_id:
            if partial_payment:
                raise ValidationError("Registe pagamentos parciais de despesas pessoais no movimento.")
            record.payment_status = "paid"
            record.payment_date = payment_date
            record.save(update_fields=["payment_status", "payment_date", "updated_at"])
            sync_qr_withholding(record)
        else:
            if record.settlement_history and record.bank_account_id != bank_account.pk:
                raise ValidationError("As parcelas deste movimento devem usar a mesma conta bancária.")
            if record.settlement_history and payment_date < date.fromisoformat(record.settlement_history[-1]["date"]):
                raise ValidationError("A data não pode ser anterior à da última parcela registada.")
            if record.payment_status == "partial" and not record.settlement_history:
                remaining = data.get("remaining_before_payment")
                if remaining is None or remaining <= ZERO or remaining > record.total_amount:
                    raise ValidationError("Indique o valor ainda em falta antes deste pagamento parcial.")
                record.previously_settled_amount = record.total_amount - remaining
            else:
                remaining = record.total_amount - (record.previously_settled_amount or ZERO) - sum(
                    (Decimal(item["amount"]) for item in record.settlement_history), ZERO,
                )
            if partial_payment:
                if amount is None or amount <= ZERO or amount > remaining:
                    raise ValidationError("Indique uma parcela positiva que não exceda o valor em falta.")
            else:
                if amount is not None:
                    raise ValidationError("Selecione pagamento parcial para indicar uma parcela.")
                amount = remaining
            if amount <= ZERO:
                raise ValidationError("Não existe um valor pendente para pagar.")
            tracked = partial_payment or bool(record.settlement_history) or record.payment_status == "partial"
            if tracked:
                if record.previously_settled_amount is None:
                    record.previously_settled_amount = ZERO
                record.settlement_history = [
                    *record.settlement_history,
                    {"amount": str(amount), "date": payment_date.isoformat(), "bank_account_id": bank_account.pk, "created_by_id": user.pk},
                ]
            record.bank_account = bank_account
            record.balance_managed = True
            if tracked:
                record.settlement_remaining = remaining - amount
            record.save(update_fields=["bank_account", "balance_managed", "previously_settled_amount", "settlement_remaining", "settlement_history", "updated_at"])
            if tracked:
                create_settlement_movement(
                    record, index=len(record.settlement_history) - 1, amount=amount,
                    payment_date=payment_date, bank_account=bank_account, created_by=user,
                )
            if amount < remaining:
                account = profile.bank_accounts.select_for_update().get(pk=bank_account.pk)
                delta = amount if record.record_type == "income" else -amount
                account.current_balance += delta
                account.save(update_fields=["current_balance"])
                record.balance_account = account
                record.balance_amount += delta
                record.payment_status = "partial"
                record.payment_date = payment_date
                record.save(update_fields=["balance_account", "balance_amount", "payment_status", "payment_date", "updated_at"])
            else:
                execute_company_financial_record(
                    record, bank_account=bank_account, payment_date=payment_date,
                    settlement_amount=amount if tracked else None,
                )
                record.bank_reconciled_at = None
                record.save(update_fields=["bank_reconciled_at", "updated_at"])
        if record.payment_status == "paid" and record.calculation_source == "tax_obligation" and record.calculation_source_id:
            obligation = profile.tax_obligations.select_for_update().filter(pk=record.calculation_source_id).first()
            if obligation is None:
                raise ValidationError("A obrigação fiscal associada não está disponível.")
            obligation.status = "paid"
            if not obligation.final_amount:
                obligation.final_amount = record.total_amount
            obligation.save(update_fields=["status", "final_amount", "updated_at"])
            ensure_next_recurring_obligation(obligation)
        if record.calculation_source == "payroll_net" and record.calculation_source_id:
            profile.payroll_calculations.filter(pk=record.calculation_source_id, net_payment_record=record).update(bank_account=bank_account)
        from .company_services import sync_fiscal
        sync_fiscal(profile, record)
        if record.payment_status == "paid":
            from .company_services import close_settled_invoice_services
            for invoice in record.service_invoices.all():
                close_settled_invoice_services(profile, invoice)
        if record.calculation_source == "qr_invoice" and (payment_date.year, payment_date.month) != (record.issue_date.year, record.issue_date.month):
            sync_company_fiscal_obligations(profile, get_company_fiscal_settings(profile), payment_date.year, payment_date.month)



class CompanyIncomePaymentView(APIView):
    def post(self, request, pk):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = CompanyIncomePaymentInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        with db_transaction.atomic():
            profile.__class__.objects.select_for_update().get(pk=profile.pk)
            record = profile.financial_records.select_for_update(of=("self",)).filter(pk=pk).select_related("bank_account").first()
            if record is None:
                return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
            if record.record_type == "income" and record.document_id and not record.settlement_parent_id:
                from .service_invoices import link_invoice_record
                invoices = list(profile.service_invoices.select_for_update().filter(document_id=record.document_id))
                for invoice in invoices:
                    link_invoice_record(profile, invoice)
                if invoices and (len(invoices) != 1 or invoices[0].record_id != record.pk):
                    db_transaction.set_rollback(True)
                    return Response({"detail": "O movimento e a fatura de serviços não correspondem ou têm associações ambíguas. Reveja os valores e as ligações antes de registar o recebimento."}, status=409)
            try:
                settle_company_record(profile, record, request.user, serializer.validated_data)
            except ValidationError as error:
                return Response({"detail": "; ".join(error.messages)}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"detail": "Pagamento ou recebimento registado.", "record": company_record_payload(record)})


class CompanyScheduledRecordsView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        all_records = profile.financial_records.filter(is_scheduled=True).exclude(calculation_source="mileage").exclude(payment_status__in=["paid", "cancelled"])
        totals = all_records.aggregate(
            incoming=Sum("total_amount", filter=Q(record_type="income")),
            outgoing=Sum("total_amount", filter=~Q(record_type="income")),
        )
        projected_delta = (totals["incoming"] or ZERO) - (totals["outgoing"] or ZERO)
        page_size = requested_page_size(request.query_params.get("page_size"), 5)
        records = profile.financial_records.filter(is_scheduled=True).exclude(calculation_source="mileage").exclude(payment_status__in=["paid", "cancelled"]).select_related("counterparty", "bank_account").order_by("scheduled_for", "due_date", "issue_date")
        page = Paginator(records, page_size).get_page(request.query_params.get("page", 1))
        return Response({
            "profile": company_profile_payload(profile, request),
            "records": [company_record_payload(record) for record in page],
            "pagination": company_list_pagination_payload(page, page_size),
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
        with db_transaction.atomic():
            records = (
                profile.financial_records.select_for_update(of=("self",))
                .filter(id__in=record_ids, is_scheduled=True)
                .exclude(calculation_source="mileage")
                .exclude(payment_status__in=["paid", "cancelled"])
                .select_related("bank_account")
                .order_by("pk")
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
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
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
        sync_company_fiscal_obligations(profile, settings_obj, year, month)
        return Response(company_fiscal_calculator_payload(request, profile, settings_obj, year, month))

    def post(self, request):
        profile = get_user_company_profile(request, "can_view_reports")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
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
                is_sme=split_post_bool(request.data, "is_sme", False),
                is_startup=split_post_bool(request.data, "is_startup", False),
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
            detail = (
                translations["company_obligations_seeded"].format(count=len(created), month=f"{month:02d}", year=year)
                if created
                else translations["company_obligations_seed_exists"]
            )
            return Response({
                "createdCount": len(created),
                "obligations": [company_obligation_payload(obligation) for obligation in created],
                "periodSummary": period_summary,
                "detail": detail,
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
        editing_mileage = None
        edit_id = str(request.query_params.get("edit") or "").strip()
        if edit_id.isdigit():
            editing_mileage = profile.mileage_expenses.filter(pk=edit_id).first()
            if editing_mileage is None:
                return Response({"detail": "Mileage trip not found."}, status=status.HTTP_404_NOT_FOUND)
            if editing_mileage.financial_record_id:
                return Response({"detail": "This mileage trip is already linked to a reimbursement and cannot be edited."}, status=status.HTTP_409_CONFLICT)
            form = CompanyMileageExpenseForm(
                instance=editing_mileage,
                profile=profile,
                fiscal_settings=fiscal_settings,
            )
        return Response({
            "profile": company_profile_payload(profile, request),
            "fields": form_schema(form, translations),
            "options": company_mileage_options_payload(profile, fiscal_settings),
            "exportEmployees": [
                {"id": employee.pk, "label": employee.name}
                for employee in profile.employees.order_by("name", "id")
            ],
            "context": build_mileage_context(profile, translations),
            "employeesCount": profile.employees.filter(is_active=True).count(),
            "vehiclesCount": profile.vehicles.filter(is_active=True).count(),
            "language": language,
            "editingMileage": company_mileage_payload(editing_mileage) if editing_mileage else None,
            "trips": [
                {
                    **company_mileage_payload(mileage),
                    "canEdit": mileage.financial_record_id is None,
                }
                for mileage in profile.mileage_expenses.select_related("employee", "vehicle").order_by("-trip_date", "-created_at")[:100]
            ],
        })

    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _, translations = translations_for_language(getattr(request.user, "language", "en"))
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
            if request.data.get("return_trip") in {True, "true", "on", "1"}:
                return_trip = CompanyMileageExpense(
                    profile=profile,
                    employee=mileage.employee,
                    vehicle=mileage.vehicle,
                    trip_date=mileage.trip_date,
                    origin=mileage.destination,
                    destination=mileage.origin,
                    purpose=f"{mileage.purpose.rstrip()[:209]} - regresso",
                    kilometers=mileage.kilometers,
                    rate_per_km=mileage.rate_per_km,
                    total_amount=mileage.total_amount,
                    notes=mileage.notes,
                )
                return_trip.save()

        return Response({
            "mileage": company_mileage_payload(mileage),
            "record": None,
            "nextUrl": "/tracker/company/calculators/mileage/",
        }, status=status.HTTP_201_CREATED)


class CompanyMileageExpenseDetailView(APIView):
    def patch(self, request, pk):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        mileage = profile.mileage_expenses.filter(pk=pk).first()
        if mileage is None:
            return Response({"detail": "Mileage trip not found."}, status=status.HTTP_404_NOT_FOUND)
        if mileage.financial_record_id:
            return Response(
                {"detail": "This mileage trip is already linked to a reimbursement and cannot be edited."},
                status=status.HTTP_409_CONFLICT,
            )
        _, translations = translations_for_language(getattr(request.user, "language", "en"))
        fiscal_settings = get_company_fiscal_settings(profile)
        empty_form = CompanyMileageExpenseForm(profile=profile, fiscal_settings=fiscal_settings)
        form = CompanyMileageExpenseForm(
            company_form_data(request, empty_form),
            instance=mileage,
            profile=profile,
            fiscal_settings=fiscal_settings,
        )
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        with db_transaction.atomic():
            mileage = form.save(commit=False)
            mileage.total_amount = decimal_money(mileage.kilometers * mileage.rate_per_km)
            mileage.save()
        return Response({
            "mileage": company_mileage_payload(mileage),
            "record": None,
            "nextUrl": "/tracker/company/calculators/mileage/",
        })


class CompanyMileageMapGenerationView(APIView):
    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        try:
            year = int(request.data.get("year"))
            month = int(request.data.get("month"))
        except (TypeError, ValueError):
            return Response({"detail": "A valid year and month are required."}, status=status.HTTP_400_BAD_REQUEST)
        if year < 2000 or year > 2100 or month < 1 or month > 12:
            return Response({"detail": "A valid year and month are required."}, status=status.HTTP_400_BAD_REQUEST)

        _, translations = translations_for_language(getattr(request.user, "language", "en"))
        with db_transaction.atomic():
            records, total_amount = create_monthly_mileage_reimbursements(
                profile,
                request.user,
                year,
                month,
                translations,
            )
            if records:
                sync_company_fiscal_obligations(
                    profile,
                    get_company_fiscal_settings(profile),
                    year,
                    month,
                )

        if not records:
            return Response({
                "detail": translations["company_mileage_no_pending_trips"],
                "createdCount": 0,
                "totalAmount": money(ZERO),
            })

        return Response({
            "detail": translations["company_mileage_reimbursements_created"].format(
                count=len(records),
                amount=f"{total_amount:.2f}",
            ),
            "createdCount": len(records),
            "totalAmount": money(total_amount),
            "records": [company_record_payload(record) for record in records],
        }, status=status.HTTP_201_CREATED)


def create_company_payroll_calculation(profile, created_by, cleaned, translations):
    result = build_payroll_calculation(cleaned)
    due_date = cleaned.get("due_date") or company_month_bounds(cleaned["period_month"].year, cleaned["period_month"].month)[1]

    with db_transaction.atomic():
        calculation = CompanyPayrollCalculation.objects.create(
            profile=profile,
            employee=cleaned.get("employee"),
            payment_kind=cleaned["payment_kind"],
            period_month=cleaned["period_month"],
            gross_amount=decimal_money(cleaned["gross_amount"]),
            taxable_allowances=decimal_money(cleaned.get("taxable_allowances") or ZERO),
            non_taxable_allowances=decimal_money(cleaned.get("non_taxable_allowances") or ZERO),
            overtime_policy=cleaned.get("overtime_policy") or "base_only",
            overtime_cap_minutes=cleaned.get("overtime_cap_minutes"),
            overtime_minutes_paid=cleaned.get("overtime_minutes_paid") or 0,
            overtime_amount=decimal_money(cleaned.get("overtime_amount") or ZERO),
            employee_social_security_rate=cleaned["employee_social_security_rate"],
            employer_social_security_rate=cleaned["employer_social_security_rate"],
            withholding_rate=cleaned["withholding_rate"],
            subject_to_social_security=cleaned.get("subject_to_social_security", False),
            employee_social_security_amount=result["employee_social_security_amount"],
            employer_social_security_amount=result["employer_social_security_amount"],
            withholding_amount=result["withholding_amount"],
            net_payment_amount=result["net_payment_amount"],
            total_company_cost=result["total_company_cost"],
            due_date=due_date,
            bank_account=cleaned.get("bank_account"),
            notes=cleaned.get("notes") or "",
        )

        if cleaned.get("create_scheduled_records"):
            period_label = cleaned["period_month"].strftime("%m/%Y")
            person_label = str(cleaned["employee"]) if cleaned.get("employee") else translations["company_no_employee_associated"]
            net_record = create_scheduled_company_record(
                profile,
                created_by,
                record_type="payroll",
                description=f"{calculation.get_payment_kind_display()} {translations['company_net_label']} - {person_label} - {period_label}"[:220],
                issue_date=cleaned["period_month"],
                due_date=due_date,
                total_amount=result["net_payment_amount"],
                category=translations["company_category_people"],
                cost_center=translations["company_payroll"],
                payment_method=translations["company_bank_transfer"],
                bank_account=cleaned.get("bank_account"),
                scheduled_for=due_date,
                calculation_source="payroll_net",
                calculation_source_id=calculation.id,
                notes=cleaned.get("notes") or "",
            )
            calculation.net_payment_record = net_record

            social_security_due_month = add_months(cleaned["period_month"], 1)
            social_security_due = clamp_day(social_security_due_month.year, social_security_due_month.month, 20)
            if result["social_security_total"] > ZERO:
                calculation.social_security_record = create_scheduled_company_record(
                    profile,
                    created_by,
                    record_type="tax",
                    description=f"{translations['social_security']} - {person_label} - {period_label}"[:220],
                    issue_date=cleaned["period_month"],
                    due_date=social_security_due,
                    total_amount=result["social_security_total"],
                    category=translations["social_security"],
                    cost_center=translations["company_category_people"],
                    payment_method=translations["company_state_payment"],
                    bank_account=cleaned.get("bank_account"),
                    scheduled_for=social_security_due,
                    calculation_source="payroll_social_security",
                    calculation_source_id=calculation.id,
                    notes=translations["company_social_security_note"],
                )

            if result["withholding_amount"] > ZERO:
                calculation.withholding_record = create_scheduled_company_record(
                    profile,
                    created_by,
                    record_type="tax",
                    description=f"{translations['company_withholding_tax']} - {person_label} - {period_label}"[:220],
                    issue_date=cleaned["period_month"],
                    due_date=social_security_due,
                    total_amount=result["withholding_amount"],
                    category=translations["company_withholding_tax"],
                    cost_center=translations["company_category_people"],
                    payment_method=translations["company_state_payment"],
                    bank_account=cleaned.get("bank_account"),
                    scheduled_for=social_security_due,
                    calculation_source="payroll_withholding",
                    calculation_source_id=calculation.id,
                )

            calculation.save(update_fields=["net_payment_record", "social_security_record", "withholding_record"])

    return calculation, result


class CompanyPayrollCalculatorView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        fiscal_settings = get_company_fiscal_settings(profile)
        form = CompanyPayrollCalculatorForm(profile=profile, fiscal_settings=fiscal_settings)
        today = now().date()
        period_start = today.replace(day=1)
        _period_start, period_end = company_month_bounds(today.year, today.month)
        form.initial.setdefault("period_month", period_start)
        form.initial.setdefault("due_date", period_end)
        form.initial.setdefault("gross_amount", Decimal("0.00"))
        form.initial.setdefault("taxable_allowances", Decimal("0.00"))
        form.initial.setdefault("non_taxable_allowances", Decimal("0.00"))
        return Response({
            "profile": company_profile_payload(profile, request),
            "fields": form_schema(form, translations),
            "context": company_payroll_context_payload(profile, translations),
        })

    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        fiscal_settings = get_company_fiscal_settings(profile)
        empty_form = CompanyPayrollCalculatorForm(profile=profile, fiscal_settings=fiscal_settings)
        form = CompanyPayrollCalculatorForm(company_form_data(request, empty_form), profile=profile, fiscal_settings=fiscal_settings)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)

        cleaned = form.cleaned_data
        calculation, result = create_company_payroll_calculation(profile, request.user, cleaned, translations)

        sync_company_fiscal_obligations(
            profile,
            fiscal_settings,
            cleaned["period_month"].year,
            cleaned["period_month"].month,
        )

        return Response({
            "result": payroll_result_payload(result),
            "calculation": company_payroll_calculation_payload(calculation),
            "context": company_payroll_context_payload(profile, translations),
            "nextUrl": "/tracker/company/scheduled/" if cleaned.get("create_scheduled_records") else "",
            "detail": translations["company_payroll_scheduled_created"] if cleaned.get("create_scheduled_records") else translations["company_payroll_saved"],
        }, status=status.HTTP_201_CREATED)


def company_salary_payment_payload(request, profile, translations, period_start=None):
    if period_start is None:
        raw_period = str(request.query_params.get("month") or "").strip()
        try:
            parsed_period = date.fromisoformat(f"{raw_period}-01") if raw_period else now().date().replace(day=1)
            period_start = parsed_period.replace(day=1)
        except ValueError:
            period_start = now().date().replace(day=1)
    default_bank = profile.bank_accounts.order_by("-is_default", "created_at").first()
    employees = []
    fiscal_settings = get_company_fiscal_settings(profile)
    for employee in profile.employees.filter(is_active=True).order_by("name"):
        overtime = company_employee_overtime_summary(profile, employee, period_start)
        calculation = (
            profile.payroll_calculations
            .filter(employee=employee, payment_kind="salary", period_month=period_start)
            .select_related("net_payment_record")
            .order_by("-created_at")
            .first()
        )
        net_record = calculation.net_payment_record if calculation else None
        employees.append({
            "id": employee.pk,
            "name": str(employee),
            "role": employee.get_role_display(),
            "defaultGrossSalary": money(employee.default_gross_salary),
            "payBasis": employee.pay_basis,
            "dailyHours": decimal_string(employee.contractual_daily_hours),
            "weeklyHours": decimal_string(employee.contractual_weekly_hours),
            "contractualMonthlyHours": decimal_string(employee.contractual_monthly_hours),
            "hourlyRate": decimal_string(overtime["hourlyRate"], "0.0001"),
            "hourlyMonthlyGross": money(hourly_monthly_gross(employee)) if employee.pay_basis == "hourly" else "",
            "subjectToSocialSecurity": employee.subject_to_social_security,
            "employeeSocialSecurityRate": decimal_string(
                employee.employee_social_security_rate
                if employee.employee_social_security_rate is not None
                else (
                    fiscal_settings.manager_employee_social_security_rate
                    if employee.role == "manager"
                    else fiscal_settings.employee_social_security_rate
                )
            ),
            "employerSocialSecurityRate": decimal_string(
                employee.employer_social_security_rate
                if employee.employer_social_security_rate is not None
                else (
                    fiscal_settings.manager_employer_social_security_rate
                    if employee.role == "manager"
                    else fiscal_settings.employer_social_security_rate
                )
            ),
            "netPaymentAmount": money(calculation.net_payment_amount) if calculation else "",
            "unpaidOvertimeMinutes": overtime["unpaidMinutes"],
            "unpaidOvertimeAmount": money(overtime["unpaidAmount"]),
            "status": (
                "overtime_pending"
                if net_record and net_record.payment_status == "paid" and overtime["unpaidMinutes"]
                else "paid"
                if net_record and net_record.payment_status == "paid"
                else "available"
            ),
        })
    return {
        "profile": company_profile_payload(profile, request),
        "period": date_value(period_start),
        "periodLabel": f"{period_start:%m/%Y}",
        "employees": employees,
        "bankAccount": company_bank_account_payload(default_bank) if default_bank else None,
        "bankAccountsUrl": "/tracker/company/bank-accounts/",
        "canPay": bool(default_bank),
        "overtimePolicies": [
            {"code": code, "label": label}
            for code, label in CompanyPayrollCalculation.OVERTIME_POLICY_CHOICES
        ],
        "translations": {
            "defaultBankLabel": translations.get("company_salary_default_account", "Default payment account"),
        },
    }


class CompanySalaryPaymentView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return Response(company_salary_payment_payload(request, profile, translations))

    def post(self, request):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        employee_id = str(request.data.get("employee") or request.data.get("employee_id") or "").strip()
        with db_transaction.atomic():
            employee = profile.employees.select_for_update().filter(pk=employee_id, is_active=True).first() if employee_id.isdigit() else None
            if employee is None:
                return Response({"detail": translations.get("company_salary_select_employee_error", "Select an active employee.")}, status=status.HTTP_400_BAD_REQUEST)
            return self._post_locked(request, profile, translations, employee)

    def _post_locked(self, request, profile, translations, employee):

        today = now().date()
        try:
            period_start = date.fromisoformat(f"{str(request.data.get('period_month') or '').strip()}-01")
        except ValueError:
            period_start = today.replace(day=1)
        calculation = (
            profile.payroll_calculations
            .filter(employee=employee, payment_kind="salary", period_month=period_start)
            .select_related("net_payment_record")
            .order_by("-created_at")
            .first()
        )

        policy = str(request.data.get("overtime_policy") or "base_only")
        if policy not in {value for value, _label in CompanyPayrollCalculation.OVERTIME_POLICY_CHOICES}:
            return Response({"detail": "Invalid overtime payment policy."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            cap_minutes = int(request.data.get("overtime_cap_minutes") or 0) if policy == "capped" else None
            if policy == "capped" and (cap_minutes is None or cap_minutes < 30):
                return Response({"detail": "Indica um limite de horas suplementares em blocos de meia hora."}, status=status.HTTP_400_BAD_REQUEST)
            quote_minutes, quote_amount = quote_overtime(
                profile,
                employee,
                period_start,
                policy=policy,
                cap_minutes=cap_minutes,
                rules=overtime_rules(get_company_fiscal_settings(profile)),
            )
            base_paid = bool(calculation and calculation.net_payment_record and calculation.net_payment_record.payment_status == "paid")
            if base_paid and (policy == "base_only" or quote_minutes == 0):
                calculation, record, created = pay_company_payroll_calculation(
                    profile,
                    calculation.pk,
                    created_by=request.user,
                    translations=translations,
                )
            else:
                bank_account = profile.bank_accounts.order_by("-is_default", "created_at").first()
                if bank_account is None:
                    return Response({"detail": translations.get("company_salary_no_account", "Create a default bank account before paying salaries.")}, status=status.HTTP_400_BAD_REQUEST)
                if base_paid:
                    gross_amount = ZERO
                elif employee.pay_basis == "hourly":
                    try:
                        worked_days = Decimal(str(request.data.get("worked_days") or "0").replace(",", "."))
                    except (ArithmeticError, TypeError, ValueError):
                        worked_days = ZERO
                    if worked_days <= ZERO:
                        return Response({"detail": "Indique o número de dias trabalhados."}, status=status.HTTP_400_BAD_REQUEST)
                    gross_amount = hourly_days_gross(employee, worked_days)
                else:
                    gross_amount = employee.default_gross_salary
                if gross_amount <= ZERO and quote_amount <= ZERO:
                    return Response({"detail": translations.get("company_salary_no_salary", "Set the employee's default gross salary or register approved overtime before paying.")}, status=status.HTTP_400_BAD_REQUEST)

                fiscal_settings = get_company_fiscal_settings(profile)
                is_manager = employee.role == "manager"
                form = CompanyPayrollCalculatorForm(
                    data={
                        "employee": str(employee.pk),
                        "payment_kind": "salary",
                        "period_month": period_start.isoformat(),
                        "gross_amount": str(gross_amount),
                        "taxable_allowances": str(quote_amount),
                        "non_taxable_allowances": "0.00",
                        "overtime_policy": policy,
                        "overtime_cap_minutes": str(cap_minutes or ""),
                        "overtime_minutes_paid": str(quote_minutes),
                        "overtime_amount": str(quote_amount),
                        "subject_to_social_security": "true" if employee.subject_to_social_security else "false",
                        "employee_social_security_rate": str(
                            employee.employee_social_security_rate
                            if employee.employee_social_security_rate is not None
                            else fiscal_settings.manager_employee_social_security_rate if is_manager else fiscal_settings.employee_social_security_rate
                        ),
                        "employer_social_security_rate": str(
                            employee.employer_social_security_rate
                            if employee.employer_social_security_rate is not None
                            else fiscal_settings.manager_employer_social_security_rate if is_manager else fiscal_settings.employer_social_security_rate
                        ),
                        "withholding_rate": str(fiscal_settings.default_irs_withholding_rate),
                        "due_date": today.isoformat() if period_start.year == today.year and period_start.month == today.month else company_month_bounds(period_start.year, period_start.month)[1].isoformat(),
                        "bank_account": str(bank_account.pk),
                        "create_scheduled_records": "true",
                        "notes": f"Horas suplementares liquidadas: {quote_minutes // 60}h{quote_minutes % 60:02d}m; saldo anterior mantido.",
                    },
                    profile=profile,
                    fiscal_settings=fiscal_settings,
                )
                if not form.is_valid():
                    return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
                calculation, _result = create_company_payroll_calculation(profile, request.user, form.cleaned_data, translations)
                if quote_minutes:
                    allocate_overtime(
                        profile,
                        employee,
                        period_start,
                        calculation,
                        request.user,
                        policy,
                        cap_minutes,
                        overtime_rules(fiscal_settings),
                    )
                calculation, record, created = pay_company_payroll_calculation(
                    profile,
                    calculation.pk,
                    created_by=request.user,
                    bank_account_id=bank_account.pk,
                    payment_date=today,
                    translations=translations,
                )
                sync_company_fiscal_obligations(profile, fiscal_settings, period_start.year, period_start.month)
        except (CompanyPayrollCalculation.DoesNotExist, ValidationError, ValueError) as error:
            if isinstance(error, CompanyPayrollCalculation.DoesNotExist):
                return Response({"detail": translations.get("company_salary_not_available", "Salary payment is no longer available.")}, status=status.HTTP_404_NOT_FOUND)
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "calculation": company_payroll_calculation_payload(calculation),
            "record": company_record_payload(record),
            "detail": translations.get(
                "company_salary_already_paid" if not created else "company_salary_created",
                "Salary was already paid." if not created else "Salary payment created.",
            ),
            "nextUrl": "/tracker/company/records/",
        }, status=status.HTTP_200_OK if not created else status.HTTP_201_CREATED)


def pay_company_payroll_calculation(profile, calculation_id, created_by, bank_account_id=None, payment_date=None, translations=None):
    """Settle the employee net payment while leaving payroll taxes separate."""
    translations = translations or {}
    with db_transaction.atomic():
        calculation = (
            CompanyPayrollCalculation.objects
            .select_for_update(of=("self",))
            .filter(profile=profile, pk=calculation_id)
            .first()
        )
        if calculation is None:
            raise CompanyPayrollCalculation.DoesNotExist
        if calculation.employee_id:
            calculation.employee = profile.employees.filter(pk=calculation.employee_id).first()

        previous_record_id = calculation.net_payment_record_id

        record = None
        if previous_record_id:
            record = (
                CompanyFinancialRecord.objects
                .select_for_update()
                .filter(profile=profile, pk=previous_record_id)
                .first()
            )

        # A second click is safe and does not debit the bank account twice.
        if record and record.payment_status == "paid" and (record.bank_reconciled_at or record.executed_at):
            return calculation, record, False

        requested_bank_id = str(bank_account_id or "").strip()
        selected_bank_id = requested_bank_id or str(record.bank_account_id if record else calculation.bank_account_id or "")
        if not selected_bank_id.isdigit():
            raise ValidationError(translations.get("company_payroll_payment_bank_required", "Select the bank account used to pay the salary."))
        bank_account = (
            CompanyBankAccount.objects
            .select_for_update()
            .filter(profile=profile, pk=selected_bank_id)
            .first()
        )
        if bank_account is None:
            raise ValidationError(translations.get("company_bank_account_not_available", "Bank account not available."))

        if record is None:
            period_label = calculation.period_month.strftime("%m/%Y")
            person_label = str(calculation.employee) if calculation.employee else translations.get("company_no_employee_associated", "No employee associated")
            record = create_scheduled_company_record(
                profile,
                created_by,
                record_type="payroll",
                description=f"{calculation.get_payment_kind_display()} {translations.get('company_net_label', 'net pay')} - {person_label} - {period_label}"[:220],
                issue_date=calculation.period_month,
                due_date=calculation.due_date,
                total_amount=calculation.net_payment_amount,
                category=translations.get("company_category_people", "People"),
                cost_center=translations.get("company_payroll", "Payroll"),
                payment_method=translations.get("company_bank_transfer", "Bank transfer"),
                bank_account=bank_account,
                scheduled_for=calculation.due_date,
                calculation_source="payroll_net",
                calculation_source_id=calculation.id,
                notes=calculation.notes,
            )
            calculation.net_payment_record = record
        else:
            record.bank_account = bank_account

        execute_company_financial_record(
            record,
            bank_account=bank_account,
            payment_date=payment_date or now().date(),
        )
        if record.calculation_source == "payroll_net":
            record.bank_reconciled_at = None
            record.save(update_fields=["bank_reconciled_at", "updated_at"])

        calculation_fields = []
        if previous_record_id != record.pk:
            calculation.net_payment_record = record
            calculation_fields.append("net_payment_record")
        if calculation.bank_account_id != bank_account.pk:
            calculation.bank_account = bank_account
            calculation_fields.append("bank_account")
        if calculation_fields:
            calculation.save(update_fields=calculation_fields)
        return calculation, record, True


class CompanyPayrollPaymentView(APIView):
    def post(self, request, calculation_id):
        profile = get_user_company_profile(request, "can_manage_payroll")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        try:
            calculation, record, created = pay_company_payroll_calculation(
                profile,
                calculation_id,
                created_by=request.user,
                bank_account_id=request.data.get("bank_account"),
                translations=translations,
            )
        except CompanyPayrollCalculation.DoesNotExist:
            return Response({"detail": "Payroll calculation not available."}, status=status.HTTP_404_NOT_FOUND)
        except ValidationError as exc:
            detail = getattr(exc, "message", None) or str(exc)
            return Response({"detail": detail}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "calculation": company_payroll_calculation_payload(calculation),
            "record": company_record_payload(record),
            "detail": translations.get(
                "company_payroll_payment_created" if created else "company_payroll_payment_already_paid",
                "Salary payment movement created." if created else "Salary payment was already recorded.",
            ),
            "nextUrl": record.get_absolute_url() if hasattr(record, "get_absolute_url") else f"/tracker/company/records/{record.pk}/",
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class CompanyCreateView(APIView):
    def get(self, request):
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return Response({"profile": None, "fields": form_schema(CompanyProfileForm(), translations)})

    def post(self, request):
        form = CompanyProfileForm(request.data)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        profile = form.save(commit=False)
        profile.owner = request.user
        profile.save()
        request.session["active_company_id"] = profile.pk
        return Response({"profile": company_profile_payload(profile, request)}, status=status.HTTP_201_CREATED)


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
        if profile and not company_access_context(request.user, profile)["can_manage_profile"]:
            return Response({"detail": "You do not have permission to edit this company."}, status=status.HTTP_403_FORBIDDEN)
        form = CompanyProfileForm(request.data, instance=profile)
        if not form.is_valid():
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        profile = form.save(commit=False)
        if not profile.pk:
            profile.owner = request.user
        profile.save()
        request.session["active_company_id"] = profile.pk
        return Response({"profile": company_profile_payload(profile, request)}, status=status.HTTP_201_CREATED)

    def patch(self, request):
        profile = get_user_company_profile(request)
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        if not company_access_context(request.user, profile)["can_manage_profile"]:
            return Response({"detail": "You do not have permission to edit this company."}, status=status.HTTP_403_FORBIDDEN)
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
        return Response({
            "profile": company_profile_payload(profile, request),
            "fields": form_schema(form, translations),
            "detail": translations["company_fiscal_settings_saved"],
        })


class CompanyResourceListView(APIView):
    def get(self, request, resource):
        config = company_resource_config(resource)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        profile = get_user_company_profile(request, None if resource in {"records", "documents"} else config.get("permission"))
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        if resource not in {"records", "documents"} and not user_can_access_company_resource(request, profile, config):
            return Response({"detail": "You do not have permission for this company resource."}, status=status.HTTP_403_FORBIDDEN)

        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        payload = company_resource_list_payload(request, profile, resource, config, translations)
        if not user_can_access_company_resource(request, profile, config):
            payload["bulkFields"] = []
            payload["bulkDeleteEnabled"] = False
            payload["bulkPayEnabled"] = False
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
        if resource == "records" and request.FILES.get("document_upload") and not company_access_context(request.user, profile)["can_manage_documents"]:
            return Response({"detail": "Permission to manage documents is required to upload a document."}, status=status.HTTP_403_FORBIDDEN)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        link_record = None
        if resource == "documents":
            link_record, valid_link_target = company_document_link_record_from_request(profile, request.data)
            if not valid_link_target:
                return Response(
                    {
                        "detail": translations.get(
                            "company_document_record_not_available",
                            "This movement does not need a document or is no longer available.",
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if link_record is not None and not company_access_context(request.user, profile)["can_manage_records"]:
                return Response({"detail": "Permission to manage records is required to link a document."}, status=status.HTTP_403_FORBIDDEN)
            if link_record is not None:
                try:
                    resolve_document_amounts_for_record(
                        link_record,
                        document_amounts_from_request(request.data),
                        request_data_value(request.data, "document_amount_resolution"),
                        request_data_value(request.data, "document_discrepancy_note"),
                        translations,
                        persist=False,
                    )
                except ValidationError as error:
                    return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        item, form = save_company_form(config, profile, request)
        if item is None:
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        if resource == "documents" and link_record is not None and isinstance(item, CompanyDocument):
            with db_transaction.atomic():
                resolve_document_amounts_for_record(
                    link_record,
                    document_amounts(item),
                    request_data_value(request.data, "document_amount_resolution"),
                    request_data_value(request.data, "document_discrepancy_note"),
                    translations,
                )
                link_record.document = item
                link_record.save(update_fields=["document", "updated_at"])
            from .project_views import sync_company_record_project_taxes

            sync_company_record_project_taxes(link_record, request.user)
            settings_obj = get_company_fiscal_settings(profile)
            sync_company_fiscal_obligations(
                profile,
                settings_obj,
                link_record.issue_date.year,
                link_record.issue_date.month,
            )
        if isinstance(item, CompanyFinancialRecord):
            from .project_views import sync_company_record_project_taxes

            sync_company_record_project_taxes(item, request.user)
            settings_obj = get_company_fiscal_settings(profile)
            sync_company_fiscal_obligations(profile, settings_obj, item.issue_date.year, item.issue_date.month)
        if isinstance(item, CompanyMembershipInvitation):
            return Response(company_invitation_item_payload(item), status=status.HTTP_201_CREATED)
        return Response(company_item_payload(item, config), status=status.HTTP_201_CREATED)


class CompanyResourceBulkView(APIView):
    def post(self, request, resource):
        config = company_resource_config(resource)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        profile = get_user_company_profile(request, config.get("permission"))
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        if not user_can_access_company_resource(request, profile, config):
            return Response({"detail": "You do not have permission for this company resource."}, status=status.HTTP_403_FORBIDDEN)
        if resource == "members":
            return Response({"detail": "Member bulk actions are not available from this endpoint."}, status=status.HTTP_400_BAD_REQUEST)
        if resource == "documents" and request_data_value(request.data, "bulk_delete") == "1" and not company_access_context(request.user, profile)["can_manage_records"]:
            ids = [int(value) for value in request_data_values(request.data, "item_ids") if str(value).isdigit()]
            if profile.documents.filter(pk__in=ids).filter(Q(financial_records__isnull=False) | Q(tax_obligations__isnull=False)).exists():
                return Response({"detail": "Permission to manage records is required to remove linked documents."}, status=status.HTTP_403_FORBIDDEN)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        return company_resource_bulk_response(profile, resource, request.data, translations, request.user)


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
        fields = form_schema(form, translations)
        payload = {
            "profile": company_profile_payload(profile, request),
            "resource": company_resource_meta(resource, config, translations),
            "fields": fields,
        }
        repeat_source_id = str(request.query_params.get("repeat") or "").strip()
        record_type = str(request.query_params.get("record_type") or "").strip()
        if resource == "records" and record_type in {"income", "expense", "payroll", "tax", "transfer"}:
            form.initial["record_type"] = record_type
            payload["fields"] = form_schema(form, translations)
        if resource == "records" and repeat_source_id.isdigit():
            repeat_source = profile.financial_records.filter(pk=repeat_source_id).first()
            if repeat_source is None:
                return Response({"detail": "Movement to repeat not found."}, status=status.HTTP_404_NOT_FOUND)
            if repeat_source.settlement_parent_id:
                return Response({"detail": "Uma parcela não pode ser repetida como movimento independente."}, status=status.HTTP_400_BAD_REQUEST)
            form.initial.update(repeated_company_record_initial(form, repeat_source))
            payload["fields"] = form_schema(form, translations)
            payload["repeatedFrom"] = {
                "id": repeat_source.pk,
                "title": str(repeat_source.description or ""),
            }
        project_id = str(request.query_params.get("project") or "").strip()
        if resource in {"records", "documents"} and project_id.isdigit():
            project = profile.projects.filter(pk=project_id).first()
            if project is not None:
                form.initial["project"] = project
                fields = form_schema(form, translations)
                payload["fields"] = fields
                payload["projectId"] = project.pk
        if resource == "documents":
            document_context = company_document_form_context(profile, request, translations)
            payload["fields"] = [document_context["linkRecordField"], *fields]
            payload["missingDocumentRecords"] = document_context["missingDocumentRecords"]
            payload["selectedMissingRecordId"] = document_context["selectedMissingRecordId"]
            payload["existingDocuments"] = document_context["existingDocuments"]
        if resource == "records" and not company_access_context(request.user, profile)["can_manage_documents"]:
            payload["fields"] = [field for field in payload["fields"] if field["name"] != "document_upload"]
        return Response(payload)


class CompanyResourceDetailView(APIView):
    def get_object(self, request, resource, pk):
        config = company_resource_config(resource)
        if not config:
            return None, None, None
        readonly = request.method == "GET" and resource in {"records", "documents"}
        profile = get_user_company_profile(request, None if readonly else config.get("permission"))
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
        payload = {
            "profile": company_profile_payload(profile, request),
            "resource": company_resource_meta(resource, config, translations),
            "item": company_item_payload(item, config),
            "fields": form_schema(form, translations),
        }
        if resource == "documents" and isinstance(item, CompanyDocument):
            payload["documentLinking"] = company_document_link_options(profile, item)
        if resource == "records" and isinstance(item, CompanyFinancialRecord):
            payload["isSettlementMovement"] = bool(item.settlement_parent_id)
            payload["settlementSourceUrl"] = f"/tracker/company/records/{item.settlement_parent_id}/" if item.settlement_parent_id else ""
            payload["settlementSummary"] = {
                "original": money(item.total_amount),
                "remaining": money(item.settlement_remaining),
                "previouslySettled": money(item.previously_settled_amount or ZERO),
                "payments": [{
                    "id": movement.pk,
                    "date": date_value(movement.payment_date),
                    "amount": money(movement.total_amount),
                    "account": str(movement.bank_account.label) if movement.bank_account else "",
                    "url": f"/tracker/company/records/{movement.pk}/",
                } for movement in item.settlement_movements.select_related("bank_account").order_by("settlement_index")],
            } if item.settlement_history else None
            payload["isReimbursementPayment"] = item.calculation_source in {"employee_reimbursement", "employee_reimbursement_correction"}
            payload["mergedIntoUrl"] = f"/tracker/company/records/{item.merged_into_id}/" if item.merged_into_id else None
            payload["mergeAudit"] = {
                "originalStatus": item.merged_original_payment_status,
                "reversedAmount": money(item.merged_reversed_balance_amount),
                "account": str(item.merged_reversed_balance_account.label) if item.merged_reversed_balance_account_id else "",
                "at": datetime_value(item.merged_at),
                "actor": str(item.merged_by.username) if item.merged_by_id else "",
            } if item.merged_into_id else None
            payload["mergedRecords"] = [{
                "id": record.pk,
                "url": f"/tracker/company/records/{record.pk}/",
                "description": str(record.description),
            } for record in item.merged_records.all()]
            payload["isQrInvoice"] = item.calculation_source == "qr_invoice"
            payload["isQrWithholding"] = item.calculation_source == "qr_withholding"
            if payload["isQrWithholding"]:
                payload["sourceRecordUrl"] = f"/tracker/company/records/{item.calculation_source_id}/"
            if item.document_id:
                payload["attachedDocument"] = {
                    "title": str(item.document.title),
                    "url": f"/tracker/company/documents/{item.document_id}/",
                    "externalUrl": item.document.source_url,
                    "downloadUrl": f"/tracker/company/documents/{item.document_id}/download/" if item.document.file else "",
                }
            payload["serviceReceipts"] = [{
                "id": receipt.pk,
                "serviceId": receipt.service_id,
                "date": date_value(receipt.service.service_date),
                "entity": str(receipt.service.counterparty.name),
                "amount": money(receipt.amount),
            } for receipt in item.service_receipts.filter(
                voided_at__isnull=True,
            ).select_related("service__counterparty")]
            if payload["isReimbursementPayment"]:
                payload["sourceExpenseUrl"] = f"/tracker/company/records/{item.calculation_source_id}/"
            if company_missing_document_records(profile).filter(pk=item.pk).exists():
                payload["missingDocumentUrl"] = (
                    f"/tracker/company/documents/{item.document_id}/edit/"
                    if item.document_id else f"/tracker/company/documents/add/?record={item.pk}"
                )
            if item.payer_employee_id:
                reimbursed = reimbursement_total(item)
                payload["reimbursement"] = {
                    "employee": str(item.payer_employee.name),
                    "outstanding": money(item.total_amount - reimbursed),
                    "canPay": item.payment_status == "paid" and item.total_amount > reimbursed,
                    "bankAccounts": [company_bank_account_payload(account) for account in profile.bank_accounts.all()],
                    "payments": [{
                        "id": payment.pk,
                        "amount": money(payment.amount),
                        "date": date_value(payment.payment_date),
                        "account": str(payment.bank_account.label),
                        "reference": str(payment.reference or ""),
                        "actor": payment.created_by.username if payment.created_by else "",
                        "url": f"/tracker/company/records/{payment.payment_record_id}/",
                        "correction": ({
                            "reason": str(payment.correction.reason),
                            "actor": payment.correction.created_by.username if payment.correction.created_by else "",
                            "at": datetime_value(payment.correction.created_at),
                        } if hasattr(payment, "correction") else None),
                    } for payment in item.reimbursements.select_related("created_by", "bank_account", "correction__created_by")],
                }
            payload["audit"] = [{
                "action": row.action, "at": datetime_value(row.created_at),
                "actor": str(row.actor_label),
                "snapshot": json.loads(row.snapshot),
            } for row in profile.record_audit.filter(record_id=item.pk).select_related("actor")[:100]]
        if resource == "obligations" and isinstance(item, CompanyTaxObligation):
            payment_record = paid_tax_obligation_record(profile, item)
            payload["payment"] = {
                "status": item.status,
                "amount": money(fiscal_obligation_amount(item)),
                "canPay": item.status not in {"paid", "not_applicable"} and fiscal_obligation_amount(item) > ZERO,
                "bankAccounts": [company_bank_account_payload(account) for account in profile.bank_accounts.all()],
                "paymentRecord": company_record_payload(payment_record) if payment_record else None,
            }
        return Response(payload)

    def patch(self, request, resource, pk):
        config, profile, item = self.get_object(request, resource, pk)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        if profile is None or item is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        original_issue_date = None
        original_payment_date = None
        original_payment_status = None
        try:
            with db_transaction.atomic():
                if isinstance(item, CompanyFinancialRecord):
                    item = profile.financial_records.select_for_update().get(pk=item.pk)
                    original_issue_date = item.issue_date
                    original_payment_date = item.payment_date
                    original_payment_status = item.payment_status
                item, form = save_company_form(config, profile, request, instance=item)
                if item is None:
                    return Response(form_error_payload(form, translations), status=status.HTTP_400_BAD_REQUEST)
                if (
                    isinstance(item, CompanyFinancialRecord)
                    and item.calculation_source == "service_receipt"
                    and item.payment_status != original_payment_status
                ):
                    if original_payment_status == "paid" and item.payment_status != "paid":
                        reverse_company_financial_record_execution(item)
                        item.executed_at = None
                        item.bank_reconciled_at = None
                        item.save(update_fields=["executed_at", "bank_reconciled_at", "updated_at"])
                    elif original_payment_status != "paid" and item.payment_status == "paid":
                        if item.balance_managed:
                            item.executed_at = now()
                            item.save(update_fields=["executed_at", "updated_at"])
                        else:
                            execute_company_financial_record(item, payment_date=item.payment_date)
                        item.bank_reconciled_at = None
                        item.save(update_fields=["bank_reconciled_at", "updated_at"])
                if resource == "obligations" and isinstance(item, CompanyTaxObligation) and item.status == "paid":
                    pay_company_tax_obligation(
                        profile,
                        item,
                        created_by=request.user,
                        translations=translations,
                    )
                    item.refresh_from_db()
        except ValidationError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        if isinstance(item, CompanyFinancialRecord):
            from .project_views import sync_company_record_project_taxes

            sync_company_record_project_taxes(item, request.user)
            settings_obj = get_company_fiscal_settings(profile)
            sync_company_fiscal_obligations(profile, settings_obj, item.issue_date.year, item.issue_date.month)
            if original_issue_date and (original_issue_date.year, original_issue_date.month) != (item.issue_date.year, item.issue_date.month):
                sync_company_fiscal_obligations(profile, settings_obj, original_issue_date.year, original_issue_date.month)
            if item.calculation_source == "qr_invoice":
                for period in {(value.year, value.month) for value in (original_payment_date, item.payment_date) if value}:
                    sync_company_fiscal_obligations(profile, settings_obj, *period)
        return Response(company_item_payload(item, config))

    def delete(self, request, resource, pk):
        config, profile, item = self.get_object(request, resource, pk)
        if not config:
            return Response({"detail": "Unknown company resource."}, status=status.HTTP_404_NOT_FOUND)
        if profile is None or item is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        if resource == "documents" and not company_access_context(request.user, profile)["can_manage_records"] and (
            item.financial_records.exists() or item.tax_obligations.exists()
        ):
            return Response({"detail": "Permission to manage records is required to remove a linked document."}, status=status.HTTP_403_FORBIDDEN)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        _deleted_count, deactivated_count, protected_count, failed_count = delete_company_instances([item])
        if deactivated_count:
            return Response({
                "deactivated": True,
                "detail": translations["company_item_deactivated"],
            })
        if protected_count:
            return Response({"detail": translations["company_delete_item_blocked"], "protected": True}, status=status.HTTP_409_CONFLICT)
        if failed_count:
            return Response({"detail": translations["company_delete_item_failed"]}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyExpenseReimbursementView(APIView):
    def post(self, request, pk):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None or not user_can_access_company_resource(request, profile, COMPANY_RESOURCE_CONFIG["records"]):
            return Response({"detail": "Not found or permission denied."}, status=status.HTTP_404_NOT_FOUND)
        try:
            reimbursement, form = record_reimbursement(profile, pk, request.user, request.data)
        except ValidationError as error:
            return Response({"detail": "; ".join(error.messages)}, status=status.HTTP_400_BAD_REQUEST)
        if reimbursement is None:
            return Response(form_error_payload(form), status=status.HTTP_400_BAD_REQUEST)
        return Response({"id": reimbursement.pk, "detail": "Reimbursement recorded."}, status=status.HTTP_201_CREATED)


class CompanyReimbursementCorrectionView(APIView):
    def post(self, request, pk, reimbursement_id):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None or not user_can_access_company_resource(request, profile, COMPANY_RESOURCE_CONFIG["records"]):
            return Response({"detail": "Not found or permission denied."}, status=status.HTTP_404_NOT_FOUND)
        try:
            correction = correct_reimbursement(profile, pk, reimbursement_id, request.user, request.data.get("reason"))
        except ValidationError as error:
            return Response({"detail": "; ".join(error.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"id": correction.pk, "detail": "Reimbursement corrected."}, status=status.HTTP_201_CREATED)


class CompanyRecordHistoryView(APIView):
    def get(self, request):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None or not user_can_access_company_resource(request, profile, COMPANY_RESOURCE_CONFIG["records"]):
            return Response({"detail": "Not found or permission denied."}, status=status.HTTP_404_NOT_FOUND)
        page = Paginator(profile.record_audit.select_related("actor"), 50).get_page(request.query_params.get("page"))
        return Response({
            "events": [{
                "id": row.pk, "recordId": row.record_id, "action": row.action,
                "at": datetime_value(row.created_at), "actor": str(row.actor_label),
                "snapshot": json.loads(row.snapshot),
            } for row in page],
            "page": page.number, "pages": page.paginator.num_pages,
        })


class CompanyTaxObligationPayView(APIView):
    def post(self, request, pk):
        profile = get_user_company_profile(request, "can_manage_records")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        obligation = profile.tax_obligations.filter(pk=pk).first()
        if obligation is None:
            return Response({"detail": "Fiscal obligation not found."}, status=status.HTTP_404_NOT_FOUND)
        bank_account_id = request.data.get("bank_account") or ""
        bank_account = profile.bank_accounts.filter(pk=bank_account_id).first() if str(bank_account_id).isdigit() else None
        if bank_account_id and bank_account is None:
            return Response({"detail": "Bank account not available."}, status=status.HTTP_400_BAD_REQUEST)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        try:
            record, created = pay_company_tax_obligation(
                profile,
                obligation,
                created_by=request.user,
                bank_account=bank_account,
                translations=translations,
            )
        except ValidationError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        obligation.refresh_from_db()
        return Response({
            "obligation": company_obligation_payload(obligation),
            "record": company_record_payload(record),
            "detail": translations.get("company_obligation_paid", "Fiscal obligation paid."),
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class CompanyDocumentLinkView(APIView):
    def post(self, request, pk):
        config = company_resource_config("documents")
        profile = get_user_company_profile(request, "can_manage_documents")
        if profile is None:
            return Response({"detail": "Create a company profile first."}, status=status.HTTP_404_NOT_FOUND)
        _language, translations = translations_for_language(getattr(request.user, "language", "en"))
        if not user_can_access_company_resource(request, profile, config):
            return Response({"detail": "You do not have permission for this company resource."}, status=status.HTTP_403_FORBIDDEN)
        if not company_access_context(request.user, profile)["can_manage_records"]:
            return Response({"detail": "Permission to manage records is required to link a document."}, status=status.HTTP_403_FORBIDDEN)
        document = profile.documents.filter(pk=pk).first()
        if document is None:
            return Response({"detail": "Document not found."}, status=status.HTTP_404_NOT_FOUND)

        record_id = str(request.data.get("record_id") or "")
        obligation_id = str(request.data.get("obligation_id") or "")
        linked = False
        if record_id.isdigit():
            record = company_missing_document_records(profile).filter(pk=record_id, document__isnull=True).first()
            if record:
                try:
                    with db_transaction.atomic():
                        resolve_document_amounts_for_record(
                            record,
                            document_amounts(document),
                            request_data_value(request.data, "document_amount_resolution"),
                            request_data_value(request.data, "document_discrepancy_note"),
                            translations,
                        )
                        record.document = document
                        record.save(update_fields=["document", "updated_at"])
                    linked = True
                except ValidationError as error:
                    return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        if obligation_id.isdigit():
            obligation = profile.tax_obligations.filter(pk=obligation_id).first()
            if obligation:
                obligation.associated_document = document
                obligation.save(update_fields=["associated_document"])
                linked = True
        if not linked:
            return Response({"detail": translations["company_document_link_select_target"]}, status=status.HTTP_400_BAD_REQUEST)
        if record_id.isdigit():
            linked_record = profile.financial_records.filter(pk=record_id).first()
            if linked_record is not None:
                from .project_views import sync_company_record_project_taxes

                sync_company_record_project_taxes(linked_record, request.user)
                settings_obj = get_company_fiscal_settings(profile)
                sync_company_fiscal_obligations(
                    profile,
                    settings_obj,
                    linked_record.issue_date.year,
                    linked_record.issue_date.month,
                )
        return Response({
            "detail": translations["company_document_linked"],
            "documentLinking": company_document_link_options(profile, document),
        })
