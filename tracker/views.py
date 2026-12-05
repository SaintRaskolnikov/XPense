from calendar import monthrange
import csv
from datetime import date, datetime, timedelta
import hashlib
from io import BytesIO
import logging
import mimetypes
import os
import unicodedata
import uuid
from urllib.parse import urlencode
import zipfile

from django.utils.timezone import now, make_aware
from django.utils.dateparse import parse_date
from django.utils.text import slugify
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, JsonResponse, HttpResponseForbidden, HttpResponseBadRequest, Http404
from django.urls import reverse
from django.db import connection, transaction as db_transaction
from django.db.utils import OperationalError, ProgrammingError
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db.models.deletion import ProtectedError, RestrictedError
from django.views.decorators.http import require_POST
from .models import (
    CompanyBankAccount,
    CompanyBankStatementLine,
    CompanyActivity,
    CompanyCounterparty,
    CompanyCostCenter,
    CompanyDocument,
    CompanyDocumentTag,
    CompanyEmployee,
    CompanyExpenseCategoryRule,
    CompanyFinancialRecord,
    CompanyFiscalSettings,
    CompanyMileageExpense,
    CompanyMembership,
    CompanyObligationAlertDismissal,
    CompanyPayrollCalculation,
    CompanyProfile,
    CompanySavedView,
    CompanyTaxObligation,
    CompanyVehicle,
    Contribution,
    Goals,
    PersonalInvestment,
    Subscription,
    TeamExpenseAlert,
    TeamSettlement,
    Transaction,
)
from .forms import (
    CompanyBankAccountForm,
    CompanyBankStatementImportForm,
    CompanyCounterpartyForm,
    CompanyDocumentForm,
    CompanyDocumentTagForm,
    CompanyEmployeeForm,
    CompanyExpenseCategoryRuleForm,
    CompanyFinancialRecordForm,
    CompanyFiscalSettingsForm,
    CompanyMileageExpenseForm,
    CompanyMembershipInvitationForm,
    CompanyMembershipForm,
    CompanyPayrollCalculatorForm,
    CompanyProfileForm,
    CompanyTaxObligationForm,
    CompanyVehicleForm,
    ContributionForm,
    GoalForm,
    PersonalInvestmentForm,
    SubscriptionForm,
    TransactionForm,
)
from user.models import Team
from django.http import HttpResponse
from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from django.utils.timezone import localtime
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP
from collections import defaultdict
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from django.db.models import Case, DecimalField, Exists, OuterRef, Prefetch, Q, Sum, Value, When
from django.db.models.functions import Coalesce, ExtractMonth, TruncDate
from XPense.context_processors import load_translations
from .company_qr import infer_vat_rate, infer_vat_treatment, invoice_issued_by_company, parse_portuguese_fiscal_qr
from .company_balance import save_manual_expense, sync_manual_expense_balance
from .company_withholding import delete_qr_withholding_for_record, sync_qr_withholding
from .fiscal_portugal import calculate_autonomous_tax_breakdown, calculate_transaction_breakdown
from .company_localization import rule_choice_label
from .investments import investment_projection


logger = logging.getLogger(__name__)
ZERO = Decimal("0.00")
CENTS = Decimal("0.01")
HUNDRED = Decimal("100.00")
MONEY_FIELD = DecimalField(max_digits=12, decimal_places=2)
QUANTITY_FIELD = DecimalField(max_digits=12, decimal_places=2)
SUPPORTED_SPLIT_MODES = {"equal", "exact", "percentage", "shares"}
MONEY_DOCUMENT_TYPES = {"issued_invoice", "received_invoice", "receipt", "payroll", "tax_proof"}


def request_translations(request):
    language = getattr(request.user, "language", None) or "en"
    try:
        return load_translations(language)
    except Exception:
        return load_translations("en")


def translate_key(request, key, **kwargs):
    text = request_translations(request).get(key, key)
    return text.format(**kwargs) if kwargs else text


def localize_company_form(form, translations):
    for field_name, field in form.fields.items():
        label = translations.get(f"company_field_{field_name}")
        if label:
            field.label = label
        if getattr(field, "empty_label", None) is not None:
            field.empty_label = translations.get("company_select_optional", field.empty_label)
        if form.__class__.__name__ in {"CompanyMembershipForm", "CompanyMembershipInvitationForm"} and field_name == "access_role":
            field.choices = [
                (value, translations.get(f"company_access_role_{value}", label))
                for value, label in field.choices
            ]
        if form.__class__.__name__ == "CompanyExpenseCategoryRuleForm" and field_name in {"default_service_kind", "default_vat_treatment"}:
            field.choices = [
                (value, rule_choice_label(field_name, value, label, translations))
                for value, label in field.choices
            ]


def coalesced_sum(field_name, **kwargs):
    return Coalesce(
        Sum(field_name, **kwargs),
        Value(ZERO, output_field=MONEY_FIELD),
        output_field=MONEY_FIELD,
    )


def signed_total(rows, type_key, amount_key):
    total = ZERO
    for row in rows:
        amount = row[amount_key] or ZERO
        total += amount if row[type_key] == 'add' else -amount
    return total


def totals_by_type(queryset, type_field):
    return queryset.values(type_field).annotate(total=coalesced_sum('amount'))


def as_money(value):
    return Decimal(value).quantize(CENTS, rounding=ROUND_HALF_UP)


def parse_decimal_input(raw_value):
    try:
        return as_money(Decimal(str(raw_value).strip()))
    except (InvalidOperation, AttributeError, ValueError):
        return None


def find_company_counterparty_by_nif(profile, nif):
    normalized_nif = str(nif or "").strip()
    if not normalized_nif:
        return None
    for counterparty in profile.counterparties.all():
        if str(counterparty.nif or "").strip() == normalized_nif:
            return counterparty
    return None


def qr_payment_method_label(translations, payment_method_code):
    code = str(payment_method_code or "").strip().lower()
    if not code:
        return ""
    return translations.get(f"company_qr_payment_method_{code}", payment_method_code)


def qr_invoice_series(invoice_number):
    if not invoice_number:
        return ""
    return str(invoice_number).split("/", 1)[0][:40]


def parse_non_negative_number(raw_value):
    try:
        value = Decimal(str(raw_value).strip())
    except (InvalidOperation, AttributeError, ValueError):
        return None
    if value < ZERO:
        return None
    return value


def normalize_split_mode(raw_mode):
    mode = str(raw_mode or "equal").strip().lower()
    if mode == "custom":
        mode = "exact"
    if mode not in SUPPORTED_SPLIT_MODES:
        mode = "equal"
    return mode


def allocate_weighted_amount(total_amount, weighted_members):
    total_weight = sum(weight for _, weight in weighted_members)
    if total_weight <= ZERO:
        return None

    total_cents = int((as_money(total_amount) * 100).to_integral_value())
    weighted_cents = []
    assigned_cents = 0

    for user_id, weight in weighted_members:
        exact_cents = (Decimal(total_cents) * weight) / total_weight
        floored_cents = int(exact_cents.to_integral_value(rounding=ROUND_FLOOR))
        weighted_cents.append([user_id, floored_cents, exact_cents - Decimal(floored_cents)])
        assigned_cents += floored_cents

    remaining_cents = total_cents - assigned_cents
    weighted_cents.sort(key=lambda row: (-row[2], row[0]))
    for idx in range(remaining_cents):
        weighted_cents[idx][1] += 1

    return {
        user_id: as_money(Decimal(cents) / 100)
        for user_id, cents, _ in weighted_cents
    }


def model_table_exists(model):
    try:
        return model._meta.db_table in connection.introspection.table_names()
    except Exception:
        return False


def model_columns_exist(model, required_columns):
    if not model_table_exists(model):
        return False
    try:
        with connection.cursor() as cursor:
            table_description = connection.introspection.get_table_description(cursor, model._meta.db_table)
        available_columns = {column.name for column in table_description}
        return all(column in available_columns for column in required_columns)
    except Exception:
        return False


def settlement_storage_ready():
    return model_columns_exist(
        TeamSettlement,
        {"status", "confirmed_at", "confirmed_by_id"},
    )


def build_team_debt_snapshot(team):
    members = list(team.users.all())
    member_ids = [member.id for member in members]
    balances = {member.id: ZERO for member in members}
    pair_debts = defaultdict(lambda: ZERO)

    contributions = (
        Contribution.objects
        .filter(
            transaction__team=team,
            excluded=False,
            transaction__transaction_type='expense',
        )
        .select_related('transaction', 'user', 'transaction__user')
    )

    settlements = []
    if settlement_storage_ready():
        try:
            settlements = (
                TeamSettlement.objects
                .filter(team=team, from_user_id__in=member_ids, to_user_id__in=member_ids)
                .select_related('from_user', 'to_user')
                .filter(status=TeamSettlement.STATUS_CONFIRMED)
            )
        except (ProgrammingError, OperationalError):
            settlements = []

    inferred_payer_by_transaction_id = {}
    for contribution in contributions:
        if contribution.paid and contribution.transaction_id not in inferred_payer_by_transaction_id:
            inferred_payer_by_transaction_id[contribution.transaction_id] = contribution.user_id

    for contribution in contributions:
        payer_id = inferred_payer_by_transaction_id.get(contribution.transaction_id) or contribution.transaction.user_id
        debtor_id = contribution.user_id
        if payer_id == debtor_id:
            continue
        amount = as_money(contribution.amount or ZERO)
        if amount <= ZERO:
            continue
        balances[debtor_id] -= amount
        balances[payer_id] += amount
        pair_debts[(debtor_id, payer_id)] += amount

    for settlement in settlements:
        amount = as_money(settlement.amount or ZERO)
        if amount <= ZERO:
            continue
        balances[settlement.from_user_id] += amount
        balances[settlement.to_user_id] -= amount
        pair_debts[(settlement.from_user_id, settlement.to_user_id)] -= amount

    return members, balances, pair_debts


def build_member_relations_for_user(request_user, members, pair_debts):
    relations = []
    for member in members:
        if member.id == request_user.id:
            continue
        my_to_member = pair_debts[(request_user.id, member.id)]
        member_to_me = pair_debts[(member.id, request_user.id)]
        net = as_money(my_to_member - member_to_me)

        if net > ZERO:
            relations.append({
                'member': member,
                'you_owe': net,
                'owes_you': ZERO,
            })
        elif net < ZERO:
            relations.append({
                'member': member,
                'you_owe': ZERO,
                'owes_you': abs(net),
            })
        else:
            relations.append({
                'member': member,
                'you_owe': ZERO,
                'owes_you': ZERO,
            })
    return relations


def build_settlement_plan(members, balances):
    members_by_id = {member.id: member for member in members}
    debtors = []
    creditors = []
    for member in members:
        balance = as_money(balances[member.id])
        if balance < ZERO:
            debtors.append([member.id, abs(balance)])
        elif balance > ZERO:
            creditors.append([member.id, balance])

    debtors.sort(key=lambda row: row[1], reverse=True)
    creditors.sort(key=lambda row: row[1], reverse=True)

    plan = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        debtor_id, debtor_amount = debtors[i]
        creditor_id, creditor_amount = creditors[j]
        payment = as_money(min(debtor_amount, creditor_amount))
        if payment > ZERO:
            plan.append({
                'from_user': members_by_id[debtor_id],
                'to_user': members_by_id[creditor_id],
                'amount': payment,
            })
        debtors[i][1] = as_money(debtor_amount - payment)
        creditors[j][1] = as_money(creditor_amount - payment)
        if debtors[i][1] <= ZERO:
            i += 1
        if creditors[j][1] <= ZERO:
            j += 1
    return plan


def user_has_company_permission(user, profile, permission=None):
    if not getattr(user, "is_authenticated", False) or profile is None:
        return False
    if profile.owner_id == user.id:
        return True
    membership = (
        profile.memberships
        .filter(user=user, is_active=True)
        .select_related("user", "employee")
        .first()
    )
    return membership.has_permission(permission) if membership else False


def get_user_company_membership(user, profile):
    if not getattr(user, "is_authenticated", False) or profile is None or profile.owner_id == user.id:
        return None
    return (
        profile.memberships
        .filter(user=user, is_active=True)
        .select_related("user", "employee")
        .first()
    )


def get_user_company_profile(request, permission=None):
    selected_id = request.session.get("active_company_id")
    profiles = CompanyProfile.objects.filter(
        Q(owner=request.user) | Q(memberships__user=request.user, memberships__is_active=True)
    ).distinct()
    profile = profiles.filter(pk=selected_id).first() if selected_id else None
    if profile is None:
        profile = profiles.filter(owner=request.user).first() or profiles.order_by("pk").first()
        if selected_id:
            request.session.pop("active_company_id", None)
    if profile and user_has_company_permission(request.user, profile, permission):
        return profile
    return None


def company_access_context(user, profile):
    is_owner = bool(profile and getattr(user, "is_authenticated", False) and profile.owner_id == user.id)
    membership = get_user_company_membership(user, profile)
    return {
        "is_owner": is_owner,
        "membership": membership,
        "can_manage_members": is_owner or bool(membership and membership.has_permission("can_manage_members")),
        "can_manage_profile": is_owner or bool(membership and membership.has_permission("can_manage_profile")),
        "can_manage_records": is_owner or bool(membership and membership.has_permission("can_manage_records")),
        "can_manage_documents": is_owner or bool(membership and membership.has_permission("can_manage_documents")),
        "can_manage_payroll": is_owner or bool(membership and membership.has_permission("can_manage_payroll")),
        "can_view_reports": is_owner or bool(membership and membership.has_permission("can_view_reports")),
    }


def company_permission_denied_response(request, translations=None):
    translations = translations or request_translations(request)
    messages.error(
        request,
        translations.get("company_permission_denied", "You do not have permission to do that in this company."),
    )
    profile = get_user_company_profile(request)
    if profile is None:
        return redirect_to_company_setup()
    return redirect("tracker:company_dashboard")


def require_company_permission(request, profile, permission):
    return user_has_company_permission(request.user, profile, permission)


def get_company_fiscal_settings(profile):
    settings, _ = CompanyFiscalSettings.objects.get_or_create(profile=profile)
    return settings


def redirect_to_company_setup():
    return redirect("user:edit_profile")


def get_company_obligation_for_user(request, pk, permission=None):
    obligation = CompanyTaxObligation.objects.select_related("profile").filter(pk=pk).first()
    if obligation is None:
        return None
    if not user_has_company_permission(request.user, obligation.profile, permission):
        raise Http404
    return obligation


def get_company_financial_record_for_user(request, pk, permission=None):
    record = (
        CompanyFinancialRecord.objects
        .select_related("profile", "counterparty", "bank_account", "document", "created_by")
        .filter(pk=pk)
        .first()
    )
    if record is None:
        return None
    if not user_has_company_permission(request.user, record.profile, permission):
        raise Http404
    return record


def get_company_resource_for_user(request, model, pk, select_related_fields=(), permission=None):
    resource = (
        model.objects
        .select_related("profile", *select_related_fields)
        .filter(pk=pk)
        .first()
    )
    if resource is None:
        return None
    if not user_has_company_permission(request.user, resource.profile, permission):
        raise Http404
    return resource


def selected_company_item_ids(request):
    return [
        int(raw_id)
        for raw_id in request.POST.getlist("item_ids")
        if str(raw_id).isdigit()
    ]


def choice_values(choices):
    return {value for value, _label in choices}


def choice_options(choices):
    return [{"value": value, "label": label} for value, label in choices]


def boolean_options(translations):
    return [
        {"value": "true", "label": translations["company_active"]},
        {"value": "false", "label": translations["company_inactive"]},
    ]


def money_text(value):
    return f"{as_money(value or ZERO):.2f} €"


def document_has_money_value(document):
    return document.document_type in MONEY_DOCUMENT_TYPES


def document_amount_text(document):
    return money_text(document.extracted_total) if document_has_money_value(document) and document.extracted_total is not None else ""


def build_expense_breakdown(records, translations, total=None):
    expenses = records.filter(record_type__in=["expense", "payroll", "tax"])
    if total is None:
        total = expenses.aggregate(total=coalesced_sum("total_amount"))["total"]

    def rows_for(field_name, label_lookup=None):
        rows = []
        raw_rows = (
            expenses
            .values(field_name)
            .annotate(total=coalesced_sum("total_amount"))
            .order_by("-total")[:6]
        )
        for row in raw_rows:
            raw_value = row[field_name] or ""
            raw_label = raw_value or translations.get("undefined", "Undefined")
            label = label_lookup.get(raw_value, raw_label) if label_lookup else raw_label
            amount = row["total"] or ZERO
            percent = int((amount / total * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if total else 0
            rows.append({
                "label": label,
                "value": money_text(amount),
                "percent": percent,
                "query_name": field_name,
                "query_value": raw_value,
            })
        return rows

    service_labels = dict(CompanyFinancialRecord.SERVICE_KIND_CHOICES)
    record_type_labels = dict(CompanyFinancialRecord.RECORD_TYPE_CHOICES)
    return {
        "total": money_text(total),
        "category_rows": rows_for("category"),
        "service_rows": rows_for("service_kind", service_labels),
        "type_rows": rows_for("record_type", record_type_labels),
    }


def selected_query_values(request, name):
    return [value.strip() for value in request.GET.getlist(name) if value.strip()]


def selected_query_ids(request, name):
    return [
        int(value)
        for value in request.GET.getlist(name)
        if str(value).isdigit()
    ]


def selected_excluded_ids(request):
    values = request.GET.getlist("excluded_ids")
    raw_values = []
    for value in values:
        raw_values.extend(part.strip() for part in str(value).split(","))
    return {int(value) for value in raw_values if value.isdigit()}


def get_company_analysis_period(request):
    today = now().date()
    default_start, default_end = company_month_bounds(today.year, today.month)
    start_date = parse_date(request.GET.get("start_date") or "") or default_start
    end_date = parse_date(request.GET.get("end_date") or "") or default_end
    if start_date > end_date:
        start_date, end_date = end_date, start_date
    return start_date, end_date


def employee_financial_record_ids(profile, employee_ids):
    record_ids = set()
    if not employee_ids:
        return record_ids

    mileage_ids = (
        CompanyMileageExpense.objects
        .filter(profile=profile, employee_id__in=employee_ids, financial_record_id__isnull=False)
        .values_list("financial_record_id", flat=True)
    )
    record_ids.update(mileage_ids)

    payroll_calculations = CompanyPayrollCalculation.objects.filter(
        profile=profile,
        employee_id__in=employee_ids,
    ).values_list("net_payment_record_id", "social_security_record_id", "withholding_record_id")
    for linked_ids in payroll_calculations:
        record_ids.update(record_id for record_id in linked_ids if record_id)
    return record_ids


def company_record_worker_map(profile, record_ids):
    worker_by_record = {}
    if not record_ids:
        return worker_by_record

    mileage_rows = (
        CompanyMileageExpense.objects
        .filter(profile=profile, financial_record_id__in=record_ids)
        .select_related("employee")
    )
    for mileage in mileage_rows:
        if mileage.employee_id:
            worker_by_record[mileage.financial_record_id] = str(mileage.employee)

    payroll_rows = (
        CompanyPayrollCalculation.objects
        .filter(
            Q(net_payment_record_id__in=record_ids)
            | Q(social_security_record_id__in=record_ids)
            | Q(withholding_record_id__in=record_ids),
            profile=profile,
        )
        .select_related("employee")
    )
    for payroll in payroll_rows:
        if not payroll.employee_id:
            continue
        worker_label = str(payroll.employee)
        for record_id in (
            payroll.net_payment_record_id,
            payroll.social_security_record_id,
            payroll.withholding_record_id,
        ):
            if record_id in record_ids:
                worker_by_record.setdefault(record_id, worker_label)
    return worker_by_record


def analysis_group_rows(rows, key, translations, limit=6):
    totals = defaultdict(lambda: ZERO)
    for row in rows:
        if row["excluded"]:
            continue
        label = row.get(key) or translations.get("undefined", "Undefined")
        totals[label] += row["amount_decimal"]
    total = sum(totals.values(), ZERO)
    grouped_rows = []
    for label, amount in sorted(totals.items(), key=lambda item: item[1], reverse=True)[:limit]:
        percent = int((amount / total * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if total else 0
        grouped_rows.append({
            "label": label,
            "value": money_text(amount),
            "percent": percent,
        })
    return grouped_rows


def percent_text(value):
    try:
        percent = Decimal(str(value or ZERO))
    except (InvalidOperation, TypeError, ValueError):
        percent = ZERO
    return f"{percent.quantize(CENTS, rounding=ROUND_HALF_UP):.2f}%"


def build_expense_analysis_summary(rows, income_total):
    included = [row for row in rows if not row["excluded"]]
    excluded = [row for row in rows if row["excluded"]]
    total = sum((row["amount_decimal"] for row in included), ZERO)
    excluded_total = sum((row["amount_decimal"] for row in excluded), ZERO)
    income_ratio = (total / income_total * HUNDRED) if income_total else ZERO
    income_ratio_bar = min(100, int(income_ratio.quantize(Decimal("1"), rounding=ROUND_HALF_UP))) if income_total else 0
    return {
        "total": money_text(total),
        "count": len(included),
        "excluded_count": len(excluded),
        "excluded_total": money_text(excluded_total),
        "income_total": money_text(income_total),
        "income_total_value": f"{as_money(income_total):.2f}",
        "income_ratio": percent_text(income_ratio),
        "income_ratio_bar": income_ratio_bar,
    }


def km_text(value):
    try:
        kilometers = Decimal(str(value or ZERO))
    except (InvalidOperation, TypeError, ValueError):
        kilometers = ZERO
    return f"{kilometers.quantize(CENTS, rounding=ROUND_HALF_UP):.2f} km"


def rate_text(value):
    try:
        rate = Decimal(str(value or ZERO))
    except (InvalidOperation, TypeError, ValueError):
        rate = ZERO
    return f"{rate.quantize(CENTS, rounding=ROUND_HALF_UP):.2f}%"


def rate_list_text(values):
    rendered = [rate_text(value) for value in values or []]
    return ", ".join(rendered) if rendered else rate_text(ZERO)


def build_mileage_context(profile, translations):
    def label(key, fallback):
        return translations.get(key, fallback)

    today = now().date()
    recent_start = today - timedelta(days=30)
    history_start = today - timedelta(days=365)
    history = profile.mileage_expenses.filter(trip_date__gte=history_start)
    recent = history.filter(trip_date__gte=recent_start)
    recent_totals = recent.aggregate(
        kilometers=Coalesce(Sum("kilometers"), Value(ZERO, output_field=QUANTITY_FIELD), output_field=QUANTITY_FIELD),
        amount=Coalesce(Sum("total_amount"), Value(ZERO, output_field=MONEY_FIELD), output_field=MONEY_FIELD),
    )
    history_totals = history.aggregate(
        kilometers=Coalesce(Sum("kilometers"), Value(ZERO, output_field=QUANTITY_FIELD), output_field=QUANTITY_FIELD),
        amount=Coalesce(Sum("total_amount"), Value(ZERO, output_field=MONEY_FIELD), output_field=MONEY_FIELD),
    )
    recent_count = recent.count()
    history_count = history.count()
    average_rate = ZERO
    if history_totals["kilometers"]:
        average_rate = Decimal(history_totals["amount"] or ZERO) / Decimal(history_totals["kilometers"])

    vehicle_totals = list(history.values("vehicle_id").annotate(
        kilometers=Coalesce(Sum("kilometers"), Value(ZERO, output_field=QUANTITY_FIELD), output_field=QUANTITY_FIELD),
        amount=Coalesce(Sum("total_amount"), Value(ZERO, output_field=MONEY_FIELD), output_field=MONEY_FIELD),
    ).order_by("-kilometers")[:4])
    vehicles_by_id = profile.vehicles.in_bulk([row["vehicle_id"] for row in vehicle_totals])
    vehicle_rows = []
    for row in vehicle_totals:
        vehicle = vehicles_by_id.get(row["vehicle_id"])
        vehicle_label = str(vehicle) if vehicle else label("company_vehicle", "Vehicle")
        if vehicle and vehicle.plate:
            vehicle_label = f"{vehicle_label} - {vehicle.plate}"
        vehicle_rows.append({
            "label": vehicle_label,
            "primary": km_text(row["kilometers"]),
            "secondary": money_text(row["amount"]),
        })

    employee_totals = list(history.values("employee_id").annotate(
        kilometers=Coalesce(Sum("kilometers"), Value(ZERO, output_field=QUANTITY_FIELD), output_field=QUANTITY_FIELD),
        amount=Coalesce(Sum("total_amount"), Value(ZERO, output_field=MONEY_FIELD), output_field=MONEY_FIELD),
    ).order_by("-kilometers")[:4])
    employees_by_id = profile.employees.in_bulk([row["employee_id"] for row in employee_totals])
    employee_rows = []
    for row in employee_totals:
        employee = employees_by_id.get(row["employee_id"])
        employee_label = str(employee) if employee else label("company_employee_collaborator", "Employee / collaborator")
        employee_rows.append({
            "label": employee_label,
            "primary": km_text(row["kilometers"]),
            "secondary": money_text(row["amount"]),
        })

    recent_trips = []
    for mileage in history.select_related("employee", "vehicle").order_by("-trip_date", "-created_at")[:4]:
        route = " -> ".join(part for part in [mileage.origin, mileage.destination] if part)
        recent_trips.append({
            "id": mileage.pk,
            "label": str(mileage.vehicle),
            "date": mileage.trip_date.strftime("%d/%m/%Y"),
            "detail": route or mileage.purpose,
            "meta": f"{mileage.employee}",
            "primary": km_text(mileage.kilometers),
            "secondary": money_text(mileage.total_amount),
            "canEdit": mileage.financial_record_id is None,
        })

    return {
        "empty": history_count == 0,
        "primary": {
            "label": label("company_mileage_last_30_days", "Last 30 days"),
            "value": money_text(recent_totals["amount"]),
            "note": label("company_mileage_recent_summary", "{kilometers} across {count} trips").format(
                kilometers=km_text(recent_totals["kilometers"]),
                count=recent_count,
            ),
        },
        "summary": [
            {"label": label("company_mileage_last_12_months", "Last 12 months"), "value": money_text(history_totals["amount"]), "note": km_text(history_totals["kilometers"])},
            {"label": label("company_mileage_trip_count_label", "Trips"), "value": str(history_count), "note": label("company_mileage_since_last_year", "in the last 12 months")},
            {"label": label("company_mileage_average_rate", "Average rate"), "value": f"{average_rate.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP):.4f} €/km", "note": label("company_mileage_weighted_average", "weighted by km")},
        ],
        "sections": [
            {"icon": "directions_car", "title": label("company_mileage_by_vehicle", "Km by vehicle"), "rows": vehicle_rows},
            {"icon": "badge", "title": label("company_mileage_by_employee", "Km by employee"), "rows": employee_rows},
        ],
        "recent_title": label("company_mileage_recent_trips", "Recent mileage"),
        "recent_trips": recent_trips,
        "empty_title": label("company_mileage_no_history", "No mileage history yet"),
        "empty_note": label("company_mileage_no_history_note", "After the first calculation, this panel will show km and cost by vehicle and employee."),
        "setup": [
            {"icon": "badge", "label": label("company_active_employees", "Active employees"), "value": profile.employees.filter(is_active=True).count(), "url": reverse("tracker:company_add_employee")},
            {"icon": "directions_car", "label": label("company_active_vehicles", "Active vehicles"), "value": profile.vehicles.filter(is_active=True).count(), "url": reverse("tracker:company_add_vehicle")},
        ],
    }


def build_fiscal_settings_context(profile, fiscal_settings, translations):
    def label(key, fallback):
        return translations.get(key, fallback)

    mileage_rate = fiscal_settings.mileage_rate_per_km or ZERO
    employee_total = (
        (fiscal_settings.employee_social_security_rate or ZERO)
        + (fiscal_settings.employer_social_security_rate or ZERO)
    )
    manager_total = (
        (fiscal_settings.manager_employee_social_security_rate or ZERO)
        + (fiscal_settings.manager_employer_social_security_rate or ZERO)
    )
    vat_profile = profile.get_vat_periodicity_display()
    if profile.vat_exempt:
        vat_profile = f"{vat_profile} - {label('company_fiscal_vat_exempt_status', 'VAT exempt')}"

    return {
        "primary": {
            "label": label("company_field_mileage_rate_per_km", "Rate per kilometre"),
            "value": f"{Decimal(mileage_rate).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP):.4f} €/km",
            "note": label("company_fiscal_mileage_hint", "Used by the mileage calculator by default."),
        },
        "sections": [
            {
                "icon": "receipt_long",
                "title": label("company_fiscal_records_snapshot", "Record defaults"),
                "rows": [
                    {"label": label("company_field_vat_periodicity", "VAT periodicity"), "value": vat_profile},
                    {"label": label("company_field_vat_rate_options", "VAT options (%)"), "value": rate_list_text(fiscal_settings.vat_rate_options)},
                    {"label": label("company_field_withholding_rate_options", "Withholding options (%)"), "value": rate_list_text(fiscal_settings.withholding_rate_options)},
                    {"label": label("company_field_other_payment_withholding_rate", "Other payments withholding (%)"), "value": rate_text(fiscal_settings.other_payment_withholding_rate)},
                ],
            },
            {
                "icon": "payments",
                "title": label("company_fiscal_payroll_snapshot", "Payroll defaults"),
                "rows": [
                    {"label": label("company_field_default_irs_withholding_rate", "Default IRS withholding (%)"), "value": rate_text(fiscal_settings.default_irs_withholding_rate)},
                    {"label": label("company_field_employee_social_security_rate", "Employee Social Security (%)"), "value": rate_text(fiscal_settings.employee_social_security_rate)},
                    {"label": label("company_field_employer_social_security_rate", "Company Social Security (%)"), "value": rate_text(fiscal_settings.employer_social_security_rate)},
                    {"label": label("company_fiscal_worker_total", "Worker + company total"), "value": rate_text(employee_total)},
                    {"label": label("company_fiscal_manager_total", "Manager total"), "value": rate_text(manager_total)},
                ],
            },
        ],
        "links_title": label("company_fiscal_used_by", "Used by"),
        "links": [
            {
                "icon": "add_card",
                "title": label("company_records_title", "Records"),
                "note": label("company_fiscal_records_usage", "VAT and withholding menus use these configured options."),
                "url": reverse("tracker:company_add_financial_record"),
            },
            {
                "icon": "route",
                "title": label("company_mileage_title", "Price per kilometre"),
                "note": label("company_fiscal_mileage_usage", "Mileage calculations use the configured kilometre rate."),
                "url": reverse("tracker:company_mileage_calculator"),
            },
            {
                "icon": "payments",
                "title": label("company_payroll", "Payroll"),
                "note": label("company_fiscal_payroll_usage", "Payroll uses Social Security and default IRS withholding rates."),
                "url": reverse("tracker:company_payroll_calculator"),
            },
        ],
    }


def query_matches(query, *values):
    if not query:
        return True
    needle = query.casefold()
    return any(needle in str(value or "").casefold() for value in values)


def page_querystring(request):
    querydict = request.GET.copy()
    querydict.pop("page", None)
    return querydict.urlencode()


def compact_query_params(querydict):
    ignored = {"page", "saved_view", "loaded_view"}
    params = {}
    for key in querydict.keys():
        if key in ignored:
            continue
        values = [value for value in querydict.getlist(key) if str(value).strip()]
        if values:
            params[key] = values
    return params


def saved_view_querystring(saved_view):
    params = {key: list(values) for key, values in (saved_view.query_params or {}).items()}
    today = now().date()
    if saved_view.date_range_mode == "current_month":
        start_date, end_date = company_month_bounds(today.year, today.month)
    elif saved_view.date_range_mode == "last_30_days":
        start_date, end_date = today - timedelta(days=29), today
    elif saved_view.date_range_mode == "current_quarter":
        quarter_month = ((today.month - 1) // 3) * 3 + 1
        start_date = date(today.year, quarter_month, 1)
        end_month = quarter_month + 2
        end_date = date(today.year, end_month, monthrange(today.year, end_month)[1])
    elif saved_view.date_range_mode == "current_year":
        start_date, end_date = date(today.year, 1, 1), date(today.year, 12, 31)
    else:
        start_date = end_date = None
    if start_date and end_date:
        params["start_date"] = [start_date.isoformat()]
        params["end_date"] = [end_date.isoformat()]
    return urlencode(params, doseq=True)


def redirect_to_saved_view(saved_view):
    query = saved_view_querystring(saved_view)
    suffix = f"loaded_view={saved_view.pk}"
    return redirect(f"{reverse('tracker:company_expense_analysis')}?{query}{'&' if query else ''}{suffix}")


def parse_bank_statement_decimal(value):
    raw_value = str(value or "").strip().replace("\xa0", "").replace(" ", "")
    raw_value = raw_value.replace("EUR", "").replace("eur", "").replace("€", "")
    if raw_value.startswith("(") and raw_value.endswith(")"):
        raw_value = f"-{raw_value[1:-1]}"
    if "," in raw_value and "." in raw_value:
        raw_value = raw_value.replace(".", "").replace(",", ".")
    else:
        raw_value = raw_value.replace(",", ".")
    return as_money(Decimal(raw_value))


def bank_statement_column_name(value):
    decomposed = unicodedata.normalize("NFKD", str(value or "").strip().casefold())
    return "".join(character for character in decomposed if character.isalnum())


def parse_bank_statement_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw_date = str(value or "").strip()
    parsed_date = parse_date(raw_date)
    if parsed_date:
        return parsed_date
    for date_format in (
        "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y",
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S",
    ):
        try:
            return datetime.strptime(raw_date, date_format).date()
        except ValueError:
            continue
    return None


def parse_bank_statement_csv(uploaded_file):
    raw_content = uploaded_file.read()
    date_headers = {"date", "data", "transactiondate", "datamov", "datademovimento", "datamovimento"}
    label_headers = {"label", "description", "descricao", "historico", "descritivo"}
    amount_headers = {"amount", "valor", "montante", "valormovimento"}
    reference_headers = {"reference", "referencia", "ref"}

    selected_rows = None
    selected_indexes = None
    for encoding in ("utf-8-sig", "cp1252", "mac_roman", "latin-1"):
        try:
            decoded = raw_content.decode(encoding)
        except UnicodeDecodeError:
            continue
        lines = decoded.splitlines()
        for delimiter in (";", ",", "\t", "|"):
            rows = list(csv.reader(lines, delimiter=delimiter))
            for header_index, header in enumerate(rows):
                names = [bank_statement_column_name(value) for value in header]
                date_index = next((i for i, name in enumerate(names) if name in date_headers), None)
                label_index = next((i for i, name in enumerate(names) if name in label_headers), None)
                amount_index = next((i for i, name in enumerate(names) if name in amount_headers), None)
                if date_index is not None and label_index is not None and amount_index is not None:
                    reference_index = next((i for i, name in enumerate(names) if name in reference_headers), None)
                    selected_rows = rows[header_index + 1:]
                    selected_indexes = (date_index, label_index, amount_index, reference_index)
                    break
            if selected_rows is not None:
                break
        if selected_rows is not None:
            break
    if selected_rows is None or selected_indexes is None:
        return

    date_index, label_index, amount_index, reference_index = selected_indexes
    for row in selected_rows:
        required_width = max(date_index, label_index, amount_index)
        if len(row) <= required_width:
            continue
        parsed_date = parse_bank_statement_date(row[date_index])
        raw_label = (row[label_index] or "").strip()
        raw_amount = (row[amount_index] or "").strip()
        if not parsed_date or not raw_label or not raw_amount:
            continue
        try:
            amount = parse_bank_statement_decimal(raw_amount)
        except (InvalidOperation, ValueError):
            continue
        yield {
            "transaction_date": parsed_date,
            "label": raw_label[:220],
            "reference": (row[reference_index] or "").strip()[:120] if reference_index is not None and len(row) > reference_index else "",
            "amount": amount,
        }


def parse_bank_statement_xlsx(uploaded_file):
    uploaded_file.seek(0)
    try:
        workbook = load_workbook(uploaded_file, read_only=True, data_only=True)
    except (KeyError, OSError, TypeError, ValueError, zipfile.BadZipFile) as error:
        raise ValueError("Invalid bank statement workbook.") from error
    try:
        for sheet in workbook.worksheets:
            rows = sheet.iter_rows(values_only=True)
            header = None
            indexes = None
            for row in rows:
                names = [bank_statement_column_name(value) for value in row]
                date_index = next((i for i, name in enumerate(names) if name in {"completeddate", "starteddate"}), None)
                label_index = next((i for i, name in enumerate(names) if name in {"description", "label", "descricao"}), None)
                amount_index = next((i for i, name in enumerate(names) if name in {"amount", "montante", "valor"}), None)
                if date_index is not None and label_index is not None and amount_index is not None:
                    header = names
                    indexes = {
                        "date": next(
                            (i for i, name in enumerate(names) if name == "completeddate"),
                            date_index,
                        ),
                        "fallback_date": date_index,
                        "label": label_index,
                        "amount": amount_index,
                        "state": next((i for i, name in enumerate(names) if name == "state"), None),
                        "reference": next(
                            (i for i, name in enumerate(names) if name in {"id", "index", "reference"}),
                            None,
                        ),
                    }
                    break
            if header is None or indexes is None:
                continue
            for row in rows:
                if indexes["state"] is not None and str(row[indexes["state"]] or "").strip().casefold() != "completed":
                    continue
                date_value = row[indexes["date"]] if len(row) > indexes["date"] else None
                transaction_date = parse_bank_statement_date(date_value)
                if transaction_date is None and indexes["fallback_date"] != indexes["date"]:
                    transaction_date = parse_bank_statement_date(row[indexes["fallback_date"]])
                label = str(row[indexes["label"]] or "").strip() if len(row) > indexes["label"] else ""
                raw_amount = row[indexes["amount"]] if len(row) > indexes["amount"] else None
                if not transaction_date or not label or raw_amount in (None, ""):
                    continue
                try:
                    amount = parse_bank_statement_decimal(raw_amount)
                except (InvalidOperation, TypeError, ValueError):
                    continue
                reference_index = indexes["reference"]
                yield {
                    "transaction_date": transaction_date,
                    "label": label[:220],
                    "reference": (
                        str(row[reference_index]).strip()[:120]
                        if reference_index is not None and len(row) > reference_index and row[reference_index] is not None
                        else ""
                    ),
                    "amount": amount,
                }
            return
    finally:
        workbook.close()


def parse_bank_statement_file(uploaded_file):
    filename = str(getattr(uploaded_file, "name", "") or "").casefold()
    if filename.endswith(".xlsx"):
        return parse_bank_statement_xlsx(uploaded_file)
    return parse_bank_statement_csv(uploaded_file)


def bank_statement_fingerprint(profile, bank_account, row):
    payload = "|".join([
        str(profile.pk),
        str(bank_account.pk if bank_account else ""),
        row["transaction_date"].isoformat(),
        f"{row['amount']:.2f}",
        row["label"].casefold(),
        row["reference"].casefold(),
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def bank_line_expected_record_type(line):
    return "income" if line.amount > 0 else "expense"


def bank_line_abs_amount(line):
    return as_money(abs(line.amount or ZERO))


def bank_line_match_candidates(line, limit=5, period_start=None, period_end=None):
    expected_type = bank_line_expected_record_type(line)
    amount = bank_line_abs_amount(line)
    if period_start or period_end:
        start = period_start or date.min
        end = period_end or date.max
    else:
        start = line.transaction_date - timedelta(days=7)
        end = line.transaction_date + timedelta(days=7)
    candidates = (
        line.profile.financial_records
        .filter(settlement_history=[], settlement_parent__isnull=True)
        .filter(total_amount=amount)
        .filter(Q(issue_date__range=[start, end]) | Q(payment_date__range=[start, end]) | Q(due_date__range=[start, end]))
        .exclude(payment_status="cancelled")
        .exclude(bank_statement_lines__status="matched")
        .select_related("counterparty", "bank_account", "payer_employee", "document", "project")
        .order_by("-issue_date", "-created_at")
    )
    if expected_type == "income":
        candidates = candidates.filter(record_type="income")
    else:
        candidates = candidates.filter(
            Q(record_type__in=["expense", "payroll", "tax"])
            | Q(calculation_source="employee_reimbursement")
        ).filter(payer_employee__isnull=True)
    if line.bank_account_id:
        candidates = candidates.filter(Q(bank_account=line.bank_account) | Q(bank_account__isnull=True))

    rows = []
    haystack = f"{line.label} {line.reference}".casefold()
    for record in candidates[:max(20, limit)]:
        score = 60
        if record.bank_account_id and line.bank_account_id and record.bank_account_id == line.bank_account_id:
            score += 10
        if record.payment_date == line.transaction_date or record.due_date == line.transaction_date:
            score += 10
        if record.invoice_number and str(record.invoice_number).casefold() in haystack:
            score += 15
        if record.counterparty and str(record.counterparty.name).casefold() in haystack:
            score += 10
        rows.append({"record": record, "score": min(score, 100), "settlement": None})

    installments = (
        line.profile.financial_records.exclude(settlement_history=[])
        .exclude(payment_status="cancelled")
        .filter(payer_employee__isnull=True)
        .exclude(calculation_source="employee_reimbursement_correction")
        .select_related("counterparty", "bank_account", "payer_employee", "document", "project")
        .prefetch_related(Prefetch(
            "bank_statement_lines",
            queryset=CompanyBankStatementLine.objects.filter(status="matched", matched_settlement_index__isnull=False),
            to_attr="matched_installment_lines",
        ))
        .prefetch_related("settlement_movements")
        .order_by("-issue_date", "-created_at")
    )
    if expected_type == "income":
        installments = installments.filter(record_type="income")
    else:
        installments = installments.filter(record_type__in=["expense", "payroll", "tax", "transfer"])
    if line.bank_account_id:
        installments = installments.filter(bank_account_id=line.bank_account_id)
    for record in installments:
        matched = {item.matched_settlement_index for item in record.matched_installment_lines}
        for index, installment in enumerate(record.settlement_history):
            installment_date = date.fromisoformat(installment["date"])
            if (
                index in matched or Decimal(installment["amount"]) != amount
                or not start <= installment_date <= end
                or (line.bank_account_id and installment["bank_account_id"] != line.bank_account_id)
            ):
                continue
            score = 70 + (10 if installment_date == line.transaction_date else 0)
            movement = next((child for child in record.settlement_movements.all() if child.settlement_index == index), None)
            rows.append({
                "record": record,
                "score": score,
                "settlement": {"index": index, "date": installment["date"], "amount": installment["amount"], "movement_id": movement.pk if movement else None},
            })
    return sorted(rows, key=lambda row: row["score"], reverse=True)[:limit]


@db_transaction.atomic
def match_bank_line_installment(profile, line_id, record_id, raw_index):
    record = profile.financial_records.select_for_update().filter(pk=record_id).first()
    line = profile.bank_statement_lines.select_for_update().filter(pk=line_id).first()
    if record is None or line is None:
        raise ValidationError("Movimento ou linha bancária indisponível.")
    if not str(raw_index).isdigit():
        raise ValidationError("Selecione uma parcela válida.")
    index = int(raw_index)
    if index >= len(record.settlement_history):
        raise ValidationError("A parcela selecionada já não está disponível.")
    installment = record.settlement_history[index]
    if line.status != "unmatched" or record.bank_statement_lines.filter(
        status="matched", matched_settlement_index=index,
    ).exists():
        raise ValidationError("A linha ou a parcela já está reconciliada.")
    if record.payment_status == "cancelled" or record.payer_employee_id or record.calculation_source == "employee_reimbursement_correction":
        raise ValidationError("Este movimento não pode ser reconciliado.")
    if (line.amount > ZERO) != (record.record_type == "income") or (
        line.amount < ZERO and record.record_type not in {"expense", "payroll", "tax", "transfer"}
    ):
        raise ValidationError("O sentido da linha bancária não corresponde à parcela.")
    if bank_line_abs_amount(line) != Decimal(installment["amount"]):
        raise ValidationError("O valor da linha bancária não corresponde à parcela.")
    if line.bank_account_id and line.bank_account_id != installment["bank_account_id"]:
        raise ValidationError("A conta bancária não corresponde à parcela.")
    line.matched_record = record
    line.matched_settlement_index = index
    line.status = "matched"
    line.matched_at = now()
    line.save(update_fields=["matched_record", "matched_settlement_index", "status", "matched_at"])
    matched_count = record.bank_statement_lines.filter(status="matched", matched_settlement_index__isnull=False).count()
    if record.payment_status == "paid" and not record.previously_settled_amount and matched_count == len(record.settlement_history):
        record.bank_reconciled_at = line.matched_at
        record.save(update_fields=["bank_reconciled_at", "updated_at"])
    return line


def activity_target_url(activity):
    route_by_type = {
        "record": "tracker:company_record_detail",
        "document": "tracker:company_document_detail",
        "obligation": "tracker:company_edit_tax_obligation",
    }
    route = route_by_type.get(activity.target_type)
    if not route:
        return ""
    return reverse(route, args=[activity.target_id])


def upsert_company_activity(profile, assigned_to, activity_type, target_type, target_id, summary, due_date, dedupe_key):
    activity, created = CompanyActivity.objects.get_or_create(
        profile=profile,
        dedupe_key=dedupe_key,
        defaults={
            "assigned_to": assigned_to,
            "activity_type": activity_type,
            "target_type": target_type,
            "target_id": target_id,
            "summary": summary,
            "due_date": due_date,
        },
    )
    if not created and activity.status == "open":
        updates = []
        if activity.summary != summary:
            activity.summary = summary
            updates.append("summary")
        if activity.due_date != due_date:
            activity.due_date = due_date
            updates.append("due_date")
        if assigned_to and activity.assigned_to_id != assigned_to.id:
            activity.assigned_to = assigned_to
            updates.append("assigned_to")
        if updates:
            activity.save(update_fields=updates)
    return activity


def company_missing_document_records(profile):
    return (
        profile.financial_records
        .filter(record_type__in=["expense", "payroll", "tax"])
        .filter(
            Q(document__isnull=True)
            | ((Q(document__file="") | Q(document__file__isnull=True)) & Q(document__source_url=""))
        )
        .exclude(payment_status__in=["draft", "cancelled"])
        .exclude(calculation_source="mileage")
        .filter(settlement_parent__isnull=True)
        .select_related("counterparty", "document")
        .order_by("-issue_date", "-created_at")
    )


def critical_company_obligations(profile, user, today):
    dismissed = CompanyObligationAlertDismissal.objects.filter(
        obligation_id=OuterRef("pk"), user=user, due_date=OuterRef("due_date"),
    )
    return profile.tax_obligations.filter(
        due_date__lte=today + timedelta(days=15), status__in=["pending", "preparing"],
    ).annotate(alert_dismissed=Exists(dismissed)).filter(alert_dismissed=False)


@db_transaction.atomic
def dismiss_company_obligation_alert(profile, user, obligation_id, due_date):
    obligation = profile.tax_obligations.select_for_update().filter(pk=obligation_id).first()
    if obligation is None:
        raise Http404
    if obligation.due_date != due_date or obligation.status not in {"pending", "preparing"} or obligation.due_date > now().date() + timedelta(days=15):
        raise ValidationError("O aviso já não está disponível ou o prazo foi alterado. Atualize a página.")
    CompanyObligationAlertDismissal.objects.update_or_create(
        obligation=obligation, user=user, defaults={"due_date": due_date},
    )


@login_required
@require_POST
def company_dismiss_obligation_alert(request, pk):
    profile = get_user_company_profile(request)
    if profile is None:
        raise Http404
    try:
        due_date = date.fromisoformat(request.POST.get("due_date", ""))
        dismiss_company_obligation_alert(profile, request.user, pk, due_date)
    except (ValueError, ValidationError):
        messages.error(request, request_translations(request).get(
            "company_dismiss_deadline_error", "Unable to dismiss this alert. Refresh the page and try again.",
        ))
    return redirect("tracker:company_dashboard")


def sync_company_activities(profile, assigned_to=None):
    today = now().date()
    missing_document_records = company_missing_document_records(profile)
    profile.activities.filter(
        activity_type="upload_document",
        target_type="record",
        dedupe_key__startswith="missing-document:record:",
        status="open",
    ).exclude(
        target_id__in=missing_document_records.values("pk"),
    ).update(
        status="done",
        completed_at=now(),
    )
    for record in missing_document_records[:25]:
        due_date = record.due_date or record.issue_date or today
        activity = upsert_company_activity(
            profile,
            assigned_to,
            "upload_document",
            "record",
            record.pk,
            f"Anexar documento: {record.description}",
            due_date,
            f"missing-document:record:{record.pk}",
        )
        if activity.status == "done":
            activity.status = "open"
            activity.completed_at = None
            activity.save(update_fields=["status", "completed_at"])

    overdue_records = (
        profile.financial_records
        .filter(due_date__lt=today)
        .exclude(payment_status__in=["paid", "cancelled"])
        .order_by("due_date")[:25]
    )
    for record in overdue_records:
        upsert_company_activity(
            profile,
            assigned_to,
            "pay",
            "record",
            record.pk,
            f"Regularizar pagamento: {record.description}",
            record.due_date or today,
            f"overdue-payment:record:{record.pk}",
        )

    due_obligations = (
        profile.tax_obligations
        .filter(due_date__lte=today + timedelta(days=15), status__in=["pending", "preparing", "late"])
        .order_by("due_date")[:25]
    )
    for obligation in due_obligations:
        upsert_company_activity(
            profile,
            assigned_to,
            "todo",
            "obligation",
            obligation.pk,
            f"Preparar obrigação fiscal: {obligation.title}",
            obligation.due_date,
            f"tax-due:obligation:{obligation.pk}",
        )

    documents_to_review = (
        profile.documents
        .filter(Q(status="to_review") | Q(accounting_status="to_review"))
        .order_by("-created_at")[:25]
    )
    for document in documents_to_review:
        upsert_company_activity(
            profile,
            assigned_to,
            "review",
            "document",
            document.pk,
            f"Rever documento: {document.title}",
            document.issue_date or today,
            f"document-review:document:{document.pk}",
        )


def render_company_management_list(request, context):
    context["page_querystring"] = page_querystring(request)
    context["company_access"] = company_access_context(request.user, context.get("profile"))
    return render(request, "company_management_list.html", context)


def render_company_management_detail(request, context):
    context["company_access"] = company_access_context(request.user, context.get("profile"))
    return render(request, "company_management_detail.html", context)


def company_month_bounds(year, month):
    last_day = monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def add_months(raw_date, months):
    target_month = raw_date.month - 1 + months
    target_year = raw_date.year + target_month // 12
    target_month = target_month % 12 + 1
    target_day = min(raw_date.day, monthrange(target_year, target_month)[1])
    return date(target_year, target_month, target_day)


def next_recurrence_date(raw_date, recurrence):
    if not raw_date or recurrence == "none":
        return None
    if recurrence == "weekly":
        return raw_date + timedelta(days=7)
    month_steps = {
        "monthly": 1,
        "bimonthly": 2,
        "quarterly": 3,
        "semiannual": 6,
        "yearly": 12,
    }
    if recurrence in month_steps:
        return add_months(raw_date, month_steps[recurrence])
    return None


def clamp_day(year, month, day):
    return date(year, month, min(day, monthrange(year, month)[1]))


def get_selected_company_month(request):
    today = now().date()
    try:
        year = int(request.GET.get("year", today.year))
        month = int(request.GET.get("month", today.month))
        if month < 1 or month > 12:
            raise ValueError
    except (TypeError, ValueError):
        year = today.year
        month = today.month
    return year, month


def obligation_amount(obligation):
    return obligation.final_amount if obligation.final_amount else obligation.estimated_amount


def percent_amount(base_amount, percent):
    return as_money((base_amount or ZERO) * (percent or ZERO) / HUNDRED)


def financial_record_bank_delta(record):
    # An employee-funded expense is a company liability, not a company-bank outflow.
    # Its bank impact is recorded separately when the reimbursement is paid.
    if record.record_type == "expense" and record.payer_employee_id:
        return ZERO
    amount = as_money(record.total_amount or ZERO)
    return amount if record.record_type == "income" or record.calculation_source == "employee_reimbursement_correction" else -amount


def create_next_recurring_financial_record(record):
    if record.recurrence == "none":
        return None
    base_date = record.scheduled_for or record.due_date or record.issue_date
    next_date = next_recurrence_date(base_date, record.recurrence)
    if not next_date or (record.recurrence_until and next_date > record.recurrence_until):
        return None
    if CompanyFinancialRecord.objects.filter(
        profile=record.profile,
        record_type=record.record_type,
        scheduled_for=next_date,
        recurrence=record.recurrence,
        total_amount=record.total_amount,
        category=record.category,
        service_kind=record.service_kind,
        is_scheduled=True,
    ).exists():
        return None

    next_issue_date = next_recurrence_date(record.issue_date, record.recurrence) or next_date
    next_due_date = next_recurrence_date(record.due_date, record.recurrence) if record.due_date else next_date
    return CompanyFinancialRecord.objects.create(
        profile=record.profile,
        created_by=record.created_by,
        record_type=record.record_type,
        description=record.description,
        counterparty=record.counterparty,
        issue_date=next_issue_date,
        due_date=next_due_date,
        amount_without_vat=record.amount_without_vat,
        vat_amount=record.vat_amount,
        withholding_amount=record.withholding_amount,
        total_amount=record.total_amount,
        category=record.category,
        cost_center=record.cost_center,
        service_kind=record.service_kind,
        is_medical_act=record.is_medical_act,
        vat_treatment=record.vat_treatment,
        payment_method=record.payment_method,
        bank_account=record.bank_account,
        balance_managed=record.balance_managed,
        payment_status="unpaid",
        accounting_status=record.accounting_status,
        notes=record.notes,
        is_scheduled=True,
        scheduled_for=next_date,
        recurrence=record.recurrence,
        recurrence_until=record.recurrence_until,
        calculation_source="recurring",
        calculation_source_id=record.pk,
        fiscal_breakdown=record.fiscal_breakdown,
    )


def ensure_next_recurring_obligation(obligation):
    if obligation.recurrence == "none" or obligation.status not in {"paid", "not_applicable"}:
        return None
    next_due = next_recurrence_date(obligation.due_date, obligation.recurrence)
    if not next_due or (obligation.recurrence_until and next_due > obligation.recurrence_until):
        return None
    if CompanyTaxObligation.objects.filter(
        profile=obligation.profile,
        obligation_type=obligation.obligation_type,
        due_date=next_due,
        recurrence=obligation.recurrence,
    ).exists():
        return None

    next_period_start = next_recurrence_date(obligation.period_start, obligation.recurrence) if obligation.period_start else None
    next_period_end = next_recurrence_date(obligation.period_end, obligation.recurrence) if obligation.period_end else None
    return CompanyTaxObligation.objects.create(
        profile=obligation.profile,
        obligation_type=obligation.obligation_type,
        title=obligation.title,
        period_start=next_period_start,
        period_end=next_period_end,
        due_date=next_due,
        responsible=obligation.responsible,
        status="pending",
        estimated_amount=obligation.estimated_amount,
        final_amount=ZERO,
        payment_entity=obligation.payment_entity,
        responsible_party=obligation.responsible_party,
        calculation_basis=obligation.calculation_basis,
        legal_reference=obligation.legal_reference,
        associated_document=None,
        alert_days_before=obligation.alert_days_before,
        notes=obligation.notes,
        recurrence=obligation.recurrence,
        recurrence_until=obligation.recurrence_until,
    )


@db_transaction.atomic
def execute_company_financial_record(record, bank_account=None, payment_date=None, settlement_amount=None):
    if record.bank_reconciled_at or (record.calculation_source == "service_receipt" and record.executed_at):
        return ZERO
    if record.record_type == "expense" and record.payer_employee_id:
        raise ValidationError("An employee-funded expense must be reimbursed through an employee reimbursement movement.")
    if record.payment_status == "partial" and settlement_amount is None:
        raise ValidationError("Indique o valor ainda em falta para concluir este pagamento parcial.")
    if settlement_amount is not None:
        if settlement_amount <= ZERO or settlement_amount > record.total_amount:
            raise ValidationError("O valor em falta deve ser positivo e não pode exceder o total do movimento.")

    active_bank_account = record.bank_account or bank_account
    if active_bank_account is None:
        raise ValidationError("This scheduled transaction needs a bank account before it can be executed.")
    active_bank_account = CompanyBankAccount.objects.select_for_update().get(
        pk=active_bank_account.pk, profile_id=record.profile_id,
    )

    delta = financial_record_bank_delta(record)
    if settlement_amount is not None:
        delta = settlement_amount if delta >= ZERO else -settlement_amount
    active_bank_account.current_balance = as_money((active_bank_account.current_balance or ZERO) + delta)
    active_bank_account.save(update_fields=["current_balance"])

    today = payment_date or now().date()
    record.bank_account = active_bank_account
    record.payment_status = "paid"
    record.payment_date = today
    record.executed_at = now()
    record.bank_reconciled_at = now()
    record.is_scheduled = False
    if record.balance_managed:
        record.balance_account = active_bank_account
        record.balance_amount = record.balance_amount + delta if settlement_amount is not None else delta
    record.save(update_fields=[
        "bank_account",
        "payment_status",
        "payment_date",
        "executed_at",
        "bank_reconciled_at",
        "is_scheduled",
        "updated_at",
        * (["balance_account", "balance_amount"] if record.balance_managed else []),
    ])
    if record.calculation_source == "qr_invoice":
        from api.views import sync_company_fiscal_obligations

        sync_qr_withholding(record)
        sync_company_fiscal_obligations(
            record.profile, get_company_fiscal_settings(record.profile), today.year, today.month,
        )
    create_next_recurring_financial_record(record)
    return delta


def reverse_company_financial_record_execution(record):
    if record.calculation_source == "service_receipt" and record.executed_at and record.bank_account_id and not record.balance_managed:
        account = CompanyBankAccount.objects.select_for_update().get(pk=record.bank_account_id)
        account.current_balance -= record.total_amount
        account.save(update_fields=["current_balance"])
        return -record.total_amount
    if record.balance_managed:
        if record.balance_account_id:
            account = CompanyBankAccount.objects.select_for_update().get(pk=record.balance_account_id)
            account.current_balance -= record.balance_amount
            account.save(update_fields=["current_balance"])
            return -record.balance_amount
        return ZERO
    if not record.bank_reconciled_at or not record.bank_account_id:
        return ZERO

    bank_account = CompanyBankAccount.objects.select_for_update().get(pk=record.bank_account_id)
    delta = financial_record_bank_delta(record)
    bank_account.current_balance = as_money((bank_account.current_balance or ZERO) - delta)
    bank_account.save(update_fields=["current_balance"])
    return -delta


def delete_company_document_file(document):
    if document.file:
        document.file.delete(save=False)


def delete_company_instance(instance):
    if isinstance(instance, CompanyFinancialRecord):
        instance = CompanyFinancialRecord.objects.select_for_update().get(pk=instance.pk)
        if instance.merged_into_id or instance.merged_records.exists():
            raise ProtectedError("Os movimentos unificados são mantidos para auditoria.", [instance])
        if instance.settlement_parent_id:
            raise ProtectedError("As parcelas não podem ser eliminadas separadamente do movimento original.", [instance])
        if instance.settlement_history and instance.bank_statement_lines.filter(status="matched").exists():
            raise ProtectedError("Desassocie as parcelas reconciliadas antes de eliminar o movimento.", [instance])
        delete_qr_withholding_for_record(instance)
        reverse_company_financial_record_execution(instance)
    elif isinstance(instance, CompanyBankAccount):
        instance = CompanyBankAccount.objects.select_for_update().get(pk=instance.pk)
    elif isinstance(instance, CompanyCostCenter):
        instance = CompanyCostCenter.objects.select_for_update().get(pk=instance.pk)
        if (instance.project_id or instance.profile.financial_records.filter(cost_center=instance.name).exists()
                or instance.profile.expense_category_rules.filter(default_cost_center=instance.name).exists()):
            raise ProtectedError("Cost center is in use.", [instance])
    elif isinstance(instance, CompanyDocument):
        if instance.service_invoices.exists():
            raise ProtectedError("Document is attached to a service invoice.", [instance])
        for record in instance.financial_records.select_for_update():
            record.document = None
            record.save(update_fields=["document", "updated_at"])
        delete_company_document_file(instance)
    instance.delete()


def delete_company_instances(instances):
    deleted_count = 0
    deactivated_count = 0
    protected_count = 0
    failed_count = 0

    for instance in instances:
        try:
            with db_transaction.atomic():
                delete_company_instance(instance)
            deleted_count += 1
        except (ProtectedError, RestrictedError):
            if isinstance(instance, (CompanyEmployee, CompanyVehicle)):
                try:
                    instance.is_active = False
                    instance.save(update_fields=["is_active"])
                    deactivated_count += 1
                except Exception:
                    failed_count += 1
                    logger.exception("Failed to deactivate company object with linked history", extra={
                        "model": instance.__class__.__name__,
                        "pk": instance.pk,
                    })
            else:
                protected_count += 1
        except Exception:
            failed_count += 1
            logger.exception("Failed to delete company object", extra={
                "model": instance.__class__.__name__,
                "pk": instance.pk,
            })

    return deleted_count, deactivated_count, protected_count, failed_count


def add_company_delete_messages(request, translations, deleted_count, deactivated_count, protected_count, failed_count):
    if deleted_count:
        messages.success(request, translations["company_items_deleted"].format(count=deleted_count))
    if deactivated_count:
        messages.info(request, translations["company_items_deactivated"].format(count=deactivated_count))
    if protected_count:
        messages.info(request, translations["company_items_delete_blocked"].format(count=protected_count))
    if failed_count:
        messages.error(request, translations["company_items_delete_failed"].format(count=failed_count))


def sum_due_records(profile, record_types, today, horizon_days):
    horizon = today + timedelta(days=horizon_days)
    return (
        profile.financial_records
        .filter(
            record_type__in=record_types,
            due_date__isnull=False,
            due_date__lte=horizon,
        )
        .exclude(payment_status__in=["paid", "cancelled"])
        .aggregate(total=coalesced_sum("total_amount"))["total"]
    )


def sum_due_obligations(profile, today, horizon_days):
    horizon = today + timedelta(days=horizon_days)
    obligations = (
        profile.tax_obligations
        .filter(due_date__lte=horizon)
        .exclude(status__in=["paid", "submitted", "not_applicable"])
    )
    return as_money(sum((obligation_amount(row) for row in obligations), ZERO))


def build_company_cashflow(profile, bank_balance, today):
    horizons = (30, 60, 90)
    max_horizon = today + timedelta(days=max(horizons))
    due_records = (
        profile.financial_records
        .filter(
            due_date__isnull=False,
            due_date__lte=max_horizon,
            record_type__in=["income", "expense", "payroll", "tax"],
        )
        .exclude(payment_status__in=["paid", "cancelled"])
        .exclude(payment_status="partial", settlement_remaining__isnull=True)
        .annotate(pending_amount=Coalesce("settlement_remaining", "total_amount"))
        .values("due_date")
        .annotate(
            receivable=Coalesce(
                Sum("pending_amount", filter=Q(record_type="income")),
                Value(ZERO),
                output_field=MONEY_FIELD,
            ),
            payable=Coalesce(
                Sum("pending_amount", filter=Q(record_type__in=["expense", "payroll", "tax"])),
                Value(ZERO),
                output_field=MONEY_FIELD,
            ),
        )
    )
    due_obligations = (
        profile.tax_obligations
        .filter(due_date__lte=max_horizon)
        .exclude(status__in=["paid", "submitted", "not_applicable"])
        .values("due_date")
        .annotate(
            total=Coalesce(
                Sum(
                    Case(
                        When(~Q(final_amount=ZERO), then="final_amount"),
                        default="estimated_amount",
                        output_field=MONEY_FIELD,
                    )
                ),
                Value(ZERO),
                output_field=MONEY_FIELD,
            )
        )
    )
    due_record_rows = list(due_records)
    due_obligation_rows = list(due_obligations)
    projections = []
    for days in horizons:
        horizon = today + timedelta(days=days)
        receivable = sum(
            (row["receivable"] for row in due_record_rows if row["due_date"] <= horizon),
            ZERO,
        )
        payable = sum(
            (row["payable"] for row in due_record_rows if row["due_date"] <= horizon),
            ZERO,
        )
        obligations = sum(
            (row["total"] for row in due_obligation_rows if row["due_date"] <= horizon),
            ZERO,
        )
        projections.append({
            "days": days,
            "amount": as_money(bank_balance + receivable - payable - obligations),
        })
    return projections


def build_default_company_obligations(profile, period_start):
    next_month = add_months(period_start, 1)
    defaults = [
        {
            "obligation_type": "invoice_communication",
            "title": f"Comunicação de faturas {period_start:%m/%Y}",
            "due_date": clamp_day(next_month.year, next_month.month, 5),
            "responsible": "accountant",
            "notes": "Prazo sugerido editável. Confirmar no calendário fiscal da AT/contabilista.",
        },
        {
            "obligation_type": "dmr",
            "title": f"DMR {period_start:%m/%Y}",
            "due_date": clamp_day(next_month.year, next_month.month, 10),
            "responsible": "accountant",
            "notes": "Checklist mensal editável para remunerações.",
        },
        {
            "obligation_type": "social_security",
            "title": f"Segurança Social {period_start:%m/%Y}",
            "due_date": clamp_day(next_month.year, next_month.month, 20),
            "responsible": "owner",
            "notes": "Associar comprovativo após pagamento.",
        },
        {
            "obligation_type": "other",
            "title": f"Enviar documentos ao contabilista {period_start:%m/%Y}",
            "due_date": clamp_day(next_month.year, next_month.month, 8),
            "responsible": "owner",
            "notes": "Pacote mensal: emitidas, recebidas, extratos, salários, impostos e notas.",
        },
    ]

    should_add_vat = (
        profile.vat_periodicity == "monthly"
        or (profile.vat_periodicity == "quarterly" and period_start.month in {3, 6, 9, 12})
    )
    if should_add_vat and not profile.vat_exempt:
        defaults.append({
            "obligation_type": "vat",
            "title": f"Rever declaração periódica de IVA {period_start:%m/%Y}",
            "due_date": clamp_day(next_month.year, next_month.month, 20),
            "responsible": "accountant",
            "notes": "Data sugerida para planeamento interno. Confirmar prazo aplicável.",
        })
    return defaults


def build_payroll_calculation(cleaned_data):
    gross_amount = as_money(cleaned_data["gross_amount"])
    taxable_allowances = as_money(cleaned_data.get("taxable_allowances") or ZERO)
    non_taxable_allowances = as_money(cleaned_data.get("non_taxable_allowances") or ZERO)
    taxable_base = as_money(gross_amount + taxable_allowances)
    subject_to_social_security = cleaned_data.get("subject_to_social_security", False)

    employee_ss = percent_amount(taxable_base, cleaned_data["employee_social_security_rate"]) if subject_to_social_security else ZERO
    employer_ss = percent_amount(taxable_base, cleaned_data["employer_social_security_rate"]) if subject_to_social_security else ZERO
    withholding = percent_amount(taxable_base, cleaned_data["withholding_rate"])
    net_payment = as_money(gross_amount + taxable_allowances + non_taxable_allowances - employee_ss - withholding)
    company_cost = as_money(gross_amount + taxable_allowances + non_taxable_allowances + employer_ss)

    return {
        "taxable_base": taxable_base,
        "employee_social_security_amount": employee_ss,
        "employer_social_security_amount": employer_ss,
        "withholding_amount": withholding,
        "net_payment_amount": net_payment,
        "total_company_cost": company_cost,
        "social_security_total": as_money(employee_ss + employer_ss),
    }


def create_scheduled_company_record(profile, created_by, **kwargs):
    defaults = {
        "profile": profile,
        "created_by": created_by,
        "amount_without_vat": kwargs.get("total_amount", ZERO),
        "vat_amount": ZERO,
        "withholding_amount": ZERO,
        "payment_status": "unpaid",
        "accounting_status": "to_review",
        "is_scheduled": True,
    }
    defaults.update(kwargs)
    if not defaults.get("scheduled_for"):
        defaults["scheduled_for"] = defaults.get("due_date") or defaults.get("issue_date") or now().date()
    return CompanyFinancialRecord.objects.create(**defaults)


@login_required
def company_create(request):
    translations = request_translations(request)
    if request.method == "POST":
        form = CompanyProfileForm(request.POST)
        if form.is_valid():
            profile = form.save(commit=False)
            profile.owner = request.user
            profile.save()
            request.session["active_company_id"] = profile.pk
            messages.success(request, translations["company_profile_saved"])
            return redirect("tracker:company_dashboard")
    else:
        form = CompanyProfileForm()
    localize_company_form(form, translations)
    return render(request, "company_form.html", {
        "form": form,
        "title": translations.get("company_create_new", "Create company"),
        "subtitle": translations.get("company_create_new_help", "Create a separate company. It will become the active company."),
        "icon": "corporate_fare",
        "submit_label": translations.get("company_create_new", "Create company"),
        "back_url": reverse("user:edit_profile"),
        "company_access": company_access_context(request.user, get_user_company_profile(request)),
    })


@login_required
def company_setup(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None and request.method != "POST":
        return redirect("user:edit_profile")
    if profile is not None and not require_company_permission(request, profile, "can_manage_profile"):
        return company_permission_denied_response(request, translations)
    if request.method == "POST":
        form = CompanyProfileForm(request.POST, instance=profile)
        if form.is_valid():
            profile = form.save(commit=False)
            if not profile.pk:
                profile.owner = request.user
            profile.save()
            messages.success(request, translations["company_profile_saved"])
            return redirect("tracker:company_dashboard")
    else:
        form = CompanyProfileForm(instance=profile)
    localize_company_form(form, translations)

    return render(request, "company_form.html", {
        "form": form,
        "title": translations["company_profile"],
        "subtitle": translations["company_profile_form_subtitle"],
        "icon": "corporate_fare",
        "submit_label": translations["company_save_profile"],
        "back_url": reverse("tracker:company_dashboard") if profile else reverse("tracker:dashboard"),
        "company_access": company_access_context(request.user, profile),
    })


@login_required
def company_dashboard(request):
    from .reimbursements import employee_reimbursement_balances
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_legal_profile_first"])
        return redirect_to_company_setup()

    year, month = get_selected_company_month(request)
    period_start, period_end = company_month_bounds(year, month)
    today = now().date()
    from api.views import sync_company_fiscal_obligations

    sync_company_fiscal_obligations(profile, get_company_fiscal_settings(profile), year, month)

    records = (
        profile.financial_records
        .filter(issue_date__range=[period_start, period_end], settlement_parent__isnull=True)
        .select_related("counterparty", "bank_account", "document", "payer_employee")
    )
    paid_records = (
        profile.financial_records.filter(payment_status="paid", settlement_history=[])
        .annotate(report_date=Coalesce("payment_date", "issue_date"))
        .filter(report_date__range=[period_start, period_end])
    )
    income_total = paid_records.filter(record_type="income").aggregate(total=coalesced_sum("total_amount"))["total"]
    expense_total = paid_records.filter(record_type__in=["expense", "payroll", "tax"]).aggregate(total=coalesced_sum("total_amount"))["total"]
    result_total = income_total - expense_total
    bank_balance = profile.bank_accounts.aggregate(total=coalesced_sum("current_balance"))["total"]

    receivable_total = (
        profile.financial_records
        .filter(record_type="income")
        .exclude(payment_status__in=["paid", "cancelled"])
        .exclude(payment_status="partial", settlement_remaining__isnull=True)
        .annotate(pending_amount=Coalesce("settlement_remaining", "total_amount"))
        .aggregate(total=coalesced_sum("pending_amount"))["total"]
    )
    payable_total = (
        profile.financial_records
        .filter(record_type__in=["expense", "payroll", "tax"])
        .exclude(payment_status__in=["paid", "cancelled"])
        .exclude(payment_status="partial", settlement_remaining__isnull=True)
        .annotate(pending_amount=Coalesce("settlement_remaining", "total_amount"))
        .aggregate(total=coalesced_sum("pending_amount"))["total"]
    )
    employee_balances = employee_reimbursement_balances(profile)
    payable_total += sum((entry["total"] for entry in employee_balances), ZERO)
    vat_liquidated = records.filter(record_type="income").aggregate(total=coalesced_sum("vat_amount"))["total"]
    vat_deductible = records.filter(record_type="expense").aggregate(total=coalesced_sum("vat_amount"))["total"]
    estimated_vat = ZERO if profile.vat_exempt else as_money(vat_liquidated - vat_deductible)

    overdue_records = (
        profile.financial_records
        .filter(due_date__lt=today)
        .exclude(payment_status__in=["paid", "cancelled"])
        .select_related("counterparty")[:8]
    )
    upcoming_obligations = (
        profile.tax_obligations
        .filter(Q(due_date__gte=today) | Q(status__in=["pending", "preparing", "late"]))
        .select_related("associated_document")
        .order_by("due_date")[:8]
    )
    critical_obligations = (
        critical_company_obligations(profile, request.user, today)
        .order_by("due_date")[:6]
    )
    missing_documents_count = company_missing_document_records(profile).count()
    unreviewed_documents_count = profile.documents.filter(
        Q(status="to_review") | Q(accounting_status="to_review")
    ).count()
    sync_company_activities(profile, request.user)
    open_activities = profile.activities.filter(status="open")
    activity_preview = [
        {
            "activity": activity,
            "url": activity_target_url(activity),
        }
        for activity in open_activities.order_by("due_date", "-created_at")[:6]
    ]
    activity_late_count = open_activities.filter(due_date__lt=today).count()
    activity_due_count = open_activities.filter(due_date=today).count()
    to_reconcile_count = profile.bank_statement_lines.filter(status="unmatched").count()

    recent_records = (
        profile.financial_records
        .select_related("counterparty", "document")
        .order_by("-issue_date", "-created_at")[:10]
    )
    recent_documents = (
        profile.documents
        .select_related("counterparty")
        .order_by("-created_at")[:8]
    )
    recent_document_rows = [
        {
            "document": document,
            "amount": document_amount_text(document),
        }
        for document in recent_documents
    ]
    scheduled_records = (
        profile.financial_records
        .filter(is_scheduled=True)
        .exclude(calculation_source="mileage")
        .exclude(payment_status__in=["paid", "cancelled"])
        .select_related("counterparty", "bank_account")
        .order_by("scheduled_for", "due_date", "issue_date")[:8]
    )

    stats = [
        {"label": translations["company_stat_bank_balance"], "value": bank_balance, "icon": "account_balance"},
        {"label": translations["company_stat_receivable"], "value": receivable_total, "icon": "call_received"},
        {"label": translations["company_stat_payable"], "value": payable_total, "icon": "call_made"},
        {"label": translations["company_stat_month_result"], "value": result_total, "icon": "monitoring"},
        {"label": translations["company_stat_month_income"], "value": income_total, "icon": "trending_up"},
        {"label": translations["company_stat_month_expenses"], "value": expense_total, "icon": "trending_down"},
        {"label": translations["company_stat_estimated_vat"], "value": estimated_vat, "icon": "receipt_long"},
        {"label": translations["company_stat_docs_to_review"], "value": unreviewed_documents_count, "icon": "draft", "is_count": True},
        {"label": translations.get("company_stat_to_reconcile", "To reconcile"), "value": to_reconcile_count, "icon": "rule", "is_count": True},
        {"label": translations.get("company_stat_due_activities", "Due activities"), "value": activity_late_count + activity_due_count, "icon": "assignment_late", "is_count": True},
    ]

    return render(request, "company_dashboard.html", {
        "profile": profile,
        "company_access": company_access_context(request.user, profile),
        "period_start": period_start,
        "period_end": period_end,
        "selected_year": year,
        "selected_month": month,
        "stats": stats,
        "unknown_partial_count": profile.financial_records.filter(payment_status="partial", settlement_remaining__isnull=True).count(),
        "cashflow_projection": build_company_cashflow(profile, bank_balance, today),
        "overdue_records": overdue_records,
        "upcoming_obligations": upcoming_obligations,
        "critical_obligations": critical_obligations,
        "missing_documents_count": missing_documents_count,
        "employee_balances": employee_balances if require_company_permission(request, profile, "can_manage_records") else [],
        "recent_records": recent_records,
        "recent_documents": recent_document_rows,
        "scheduled_records": scheduled_records,
        "scheduled_records_count": profile.financial_records.filter(is_scheduled=True).exclude(calculation_source="mileage").exclude(payment_status__in=["paid", "cancelled"]).count(),
        "expense_breakdown": build_expense_breakdown(paid_records, translations, total=expense_total),
        "to_reconcile_count": to_reconcile_count,
        "activity_late_count": activity_late_count,
        "activity_due_count": activity_due_count,
        "activity_preview": activity_preview,
        "bank_accounts": profile.bank_accounts.all()[:4],
        "employees": profile.employees.filter(is_active=True)[:6],
        "vehicles": profile.vehicles.filter(is_active=True)[:6],
        "counterparties": profile.counterparties.all()[:8],
    })


@login_required
def company_expense_analysis(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_view_reports"):
        return company_permission_denied_response(request, translations)

    if request.method == "POST":
        view_name = (request.POST.get("saved_view_name") or "").strip()
        query_params = compact_query_params(request.GET)
        is_default = request.POST.get("is_default") == "on"
        if not view_name:
            messages.info(request, translations.get("company_saved_view_name_required", "Give this view a name."))
        elif not query_params:
            messages.info(request, translations.get("company_saved_view_filters_required", "Choose filters before saving a view."))
        else:
            saved_view, _created = CompanySavedView.objects.update_or_create(
                profile=profile,
                target="expense_analysis",
                name=view_name,
                defaults={
                    "owner": request.user,
                    "query_params": query_params,
                    "date_range_mode": request.POST.get("date_range_mode") or "custom",
                    "is_default": is_default,
                },
            )
            if is_default:
                profile.saved_views.filter(target="expense_analysis", is_default=True).exclude(pk=saved_view.pk).update(is_default=False)
            messages.success(request, translations.get("company_saved_view_saved", "Saved view created."))
        return redirect(f"{reverse('tracker:company_expense_analysis')}?{page_querystring(request)}")

    selected_saved_view_id = request.GET.get("saved_view")
    if selected_saved_view_id and str(selected_saved_view_id).isdigit():
        saved_view = profile.saved_views.filter(
            pk=selected_saved_view_id,
            target="expense_analysis",
        ).first()
        if saved_view:
            return redirect_to_saved_view(saved_view)
    if not request.GET:
        default_view = profile.saved_views.filter(target="expense_analysis", is_default=True).first()
        if default_view:
            return redirect_to_saved_view(default_view)

    start_date, end_date = get_company_analysis_period(request)
    outflow_types = ["expense", "payroll", "tax"]
    record_type_labels = dict(CompanyFinancialRecord.RECORD_TYPE_CHOICES)
    service_kind_labels = dict(CompanyFinancialRecord.SERVICE_KIND_CHOICES)
    payment_status_labels = dict(CompanyFinancialRecord.PAYMENT_STATUS_CHOICES)

    selected_record_types = [
        value for value in selected_query_values(request, "record_type")
        if value in outflow_types
    ] or outflow_types
    selected_categories = selected_query_values(request, "category")
    selected_cost_centers = selected_query_values(request, "cost_center")
    selected_service_kinds = [
        value for value in selected_query_values(request, "service_kind")
        if value in service_kind_labels
    ]
    selected_payment_statuses = [
        value for value in selected_query_values(request, "payment_status")
        if value in payment_status_labels
    ]
    selected_counterparty_ids = selected_query_ids(request, "counterparty")
    selected_employee_ids = selected_query_ids(request, "employee")
    excluded_ids = selected_excluded_ids(request)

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
        amount = as_money(record.total_amount or ZERO)
        entity = record.counterparty.name if record.counterparty else ""
        worker = worker_by_record.get(record.pk, "")
        rows.append({
            "id": record.pk,
            "record": record,
            "date": record.issue_date,
            "description": record.description,
            "record_type": record.record_type,
            "record_type_label": record_type_labels.get(record.record_type, record.record_type),
            "category": record.category,
            "cost_center": record.cost_center,
            "service_kind": record.service_kind,
            "service_kind_label": service_kind_labels.get(record.service_kind, record.service_kind),
            "entity": entity,
            "worker": worker,
            "payment_status": payment_status_labels.get(record.payment_status, record.payment_status),
            "amount_decimal": amount,
            "amount": money_text(amount),
            "amount_value": f"{amount:.2f}",
            "excluded": record.pk in excluded_ids,
        })

    category_choices = [
        {"value": value, "label": value}
        for value in base_records.exclude(category="").values_list("category", flat=True).distinct().order_by("category")
    ]
    cost_center_choices = [
        {"value": value, "label": value}
        for value in base_records.exclude(cost_center="").values_list("cost_center", flat=True).distinct().order_by("cost_center")
    ]
    entity_choices = [
        {"value": str(counterparty.pk), "label": counterparty.name}
        for counterparty in profile.counterparties.all()
    ]
    employee_choices = [
        {"value": str(employee.pk), "label": employee.name}
        for employee in profile.employees.all()
    ]
    income_total = (
        profile.financial_records
        .filter(record_type="income", issue_date__range=[start_date, end_date], settlement_parent__isnull=True)
        .aggregate(total=coalesced_sum("total_amount"))["total"]
    )
    summary = build_expense_analysis_summary(rows, income_total)
    analysis_groups = {
        "category": analysis_group_rows(rows, "category", translations),
        "record_type": analysis_group_rows(rows, "record_type_label", translations),
        "entity": analysis_group_rows(rows, "entity", translations),
        "worker": analysis_group_rows(rows, "worker", translations),
    }

    return render(request, "company_expense_analysis.html", {
        "profile": profile,
        "start_date": start_date,
        "end_date": end_date,
        "rows": rows,
        "summary": summary,
        "analysis_groups": analysis_groups,
        "record_type_choices": [
            {"value": value, "label": record_type_labels[value]}
            for value in outflow_types
        ],
        "category_choices": category_choices,
        "cost_center_choices": cost_center_choices,
        "service_kind_choices": [
            {"value": value, "label": label}
            for value, label in CompanyFinancialRecord.SERVICE_KIND_CHOICES
        ],
        "payment_status_choices": [
            {"value": value, "label": label}
            for value, label in CompanyFinancialRecord.PAYMENT_STATUS_CHOICES
        ],
        "entity_choices": entity_choices,
        "employee_choices": employee_choices,
        "selected_record_types": selected_record_types,
        "selected_categories": selected_categories,
        "selected_cost_centers": selected_cost_centers,
        "selected_service_kinds": selected_service_kinds,
        "selected_payment_statuses": selected_payment_statuses,
        "selected_counterparty_values": [str(value) for value in selected_counterparty_ids],
        "selected_employee_values": [str(value) for value in selected_employee_ids],
        "saved_views": profile.saved_views.filter(target="expense_analysis"),
        "loaded_saved_view_id": request.GET.get("loaded_view") or "",
        "excluded_ids_value": ",".join(str(value) for value in sorted(excluded_ids)),
    })


@login_required
@require_POST
def company_delete_saved_view(request, pk):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_view_reports"):
        return company_permission_denied_response(request, translations)

    deleted_count, _ = profile.saved_views.filter(pk=pk).delete()
    if deleted_count:
        messages.success(request, translations.get("company_saved_view_deleted", "Saved view deleted."))
    return redirect("tracker:company_expense_analysis")


def render_company_child_form(request, form_class, title, subtitle, icon, success_message, anchor, scoped=False, uses_files=False, permission="can_manage_records"):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if permission and not require_company_permission(request, profile, permission):
        return company_permission_denied_response(request, translations)

    form_kwargs = {"profile": profile} if scoped else {}
    if request.method == "POST":
        if uses_files:
            form = form_class(request.POST, request.FILES, **form_kwargs)
        else:
            form = form_class(request.POST, **form_kwargs)
        if form.is_valid():
            instance = form.save(commit=False)
            if hasattr(instance, "profile_id"):
                instance.profile = profile
            if hasattr(instance, "uploaded_by_id"):
                instance.uploaded_by = request.user
            if hasattr(instance, "created_by_id"):
                instance.created_by = request.user
            with db_transaction.atomic():
                if isinstance(instance, CompanyFinancialRecord):
                    save_manual_expense(instance, creating=True)
                else:
                    instance.save()
                if hasattr(form, "save_m2m"):
                    form.save_m2m()
            if isinstance(instance, CompanyTaxObligation):
                ensure_next_recurring_obligation(instance)
            messages.success(request, translations[success_message])
            return redirect(f"{reverse('tracker:company_dashboard')}#{anchor}")
    else:
        form = form_class(**form_kwargs)
    localize_company_form(form, translations)

    return render(request, "company_form.html", {
        "form": form,
        "profile": profile,
        "title": translations[title],
        "subtitle": translations[subtitle],
        "icon": icon,
        "submit_label": translations["save"],
        "back_url": f"{reverse('tracker:company_dashboard')}#{anchor}",
        "company_access": company_access_context(request.user, profile),
    })


@login_required
def company_bank_accounts(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()

    if request.method == "POST":
        if not require_company_permission(request, profile, "can_manage_records"):
            return company_permission_denied_response(request, translations)

        selected_ids = selected_company_item_ids(request)
        if request.POST.get("bulk_delete") == "1":
            if not selected_ids:
                messages.info(request, translations["company_bank_accounts_select_one"])
            else:
                accounts_to_delete = list(profile.bank_accounts.filter(id__in=selected_ids))
                add_company_delete_messages(
                    request,
                    translations,
                    *delete_company_instances(accounts_to_delete),
                )
            return redirect("tracker:company_bank_accounts")

        bulk_default = request.POST.get("bulk_is_default") or ""

        if not selected_ids:
            messages.info(request, translations["company_bank_accounts_select_one"])
        elif bulk_default == "default":
            if len(selected_ids) != 1:
                messages.info(request, translations["company_bank_accounts_choose_single_default"])
            else:
                with db_transaction.atomic():
                    profile.bank_accounts.update(is_default=False)
                    updated_count = profile.bank_accounts.filter(id=selected_ids[0]).update(is_default=True)
                messages.success(request, translations["company_bank_accounts_bulk_updated"].format(count=updated_count))
        elif bulk_default == "not_default":
            updated_count = profile.bank_accounts.filter(id__in=selected_ids).update(is_default=False)
            messages.success(request, translations["company_bank_accounts_bulk_updated"].format(count=updated_count))
        else:
            messages.info(request, translations["company_bank_accounts_choose_action"])
        return redirect("tracker:company_bank_accounts")

    query = (request.GET.get("q") or "").strip()
    default_status = request.GET.get("default_status") or ""
    accounts = profile.bank_accounts.all()
    if default_status == "default":
        accounts = accounts.filter(is_default=True)
    elif default_status == "not_default":
        accounts = accounts.filter(is_default=False)

    account_items = [
        account for account in accounts
        if query_matches(query, account.label, account.bank_name, account.iban)
    ]
    items_page = Paginator(account_items, 20).get_page(request.GET.get("page", 1))
    rows = [
        {
            "pk": account.pk,
            "icon": "account_balance",
            "title": account.label,
            "subtitle": account.bank_name or translations["company_no_bank"],
            "chips": [
                translations["company_primary_account"] if account.is_default else translations["company_not_primary_account"],
            ],
            "amount": money_text(account.current_balance),
        }
        for account in items_page
    ]

    return render_company_management_list(request, {
        "profile": profile,
        "page_title": translations["company_bank_accounts_title"],
        "page_eyebrow": translations["company_bank"],
        "page_icon": "account_balance",
        "items_page": items_page,
        "rows": rows,
        "query": query,
        "search_label": translations["company_bank_accounts_search"],
        "search_placeholder": translations["company_bank_accounts_search_placeholder"],
        "filters": [
            {
                "name": "default_status",
                "label": translations["company_primary"],
                "selected": default_status,
                "empty_label": translations["company_all_primary_statuses"],
                "options": [
                    {"value": "default", "label": translations["company_primary_account"]},
                    {"value": "not_default", "label": translations["company_not_primary_account"]},
                ],
            },
        ],
        "bulk_fields": [
            {
                "name": "bulk_is_default",
                "label": translations["company_bulk_primary_account"],
                "empty_label": translations["company_keep_primary_status"],
                "options": [
                    {"value": "default", "label": translations["company_mark_primary_account"]},
                    {"value": "not_default", "label": translations["company_remove_primary_account"]},
                ],
            },
        ],
        "list_url_name": "tracker:company_bank_accounts",
        "add_url_name": "tracker:company_add_bank_account",
        "detail_url_name": "tracker:company_bank_account_detail",
        "edit_url_name": "tracker:company_edit_bank_account",
        "delete_url_name": "tracker:company_delete_bank_account",
        "add_label": translations["company_account"],
        "empty_message": translations["company_no_filtered_bank_accounts"],
        "pagination_label": translations["company_bank_accounts_pagination"],
        "bulk_delete_enabled": True,
        "bulk_delete_confirm": translations["company_bulk_delete_confirm"],
        "delete_label": translations["delete"],
    })


@login_required
def company_add_bank_account(request):
    return render_company_child_form(
        request,
        CompanyBankAccountForm,
        "company_bank_account_title",
        "company_bank_account_form_subtitle",
        "account_balance",
        "company_bank_account_added",
        "banking",
    )


@login_required
def company_bank_account_detail(request, pk):
    translations = request_translations(request)
    account = get_company_resource_for_user(request, CompanyBankAccount, pk)
    if account is None:
        messages.info(request, translations["company_bank_account_not_available"])
        return redirect("tracker:company_bank_accounts")

    return render_company_management_detail(request, {
        "profile": account.profile,
        "page_title": account.label,
        "page_eyebrow": translations["company_bank_account_detail"],
        "page_icon": "account_balance",
        "meta": [
            translations["company_primary_account"] if account.is_default else translations["company_not_primary_account"],
            money_text(account.current_balance),
        ],
        "sections": [
            {
                "eyebrow": translations["company_bank"],
                "title": translations["company_bank_account_detail"],
                "items": [
                    {"label": translations["company_field_label"], "value": account.label},
                    {"label": translations["company_field_bank_name"], "value": account.bank_name},
                    {"label": translations["company_field_iban"], "value": account.iban},
                    {"label": translations["company_field_is_default"], "value": translations["yes"] if account.is_default else translations["no"]},
                ],
            },
            {
                "eyebrow": translations["company_amounts"],
                "title": translations["company_balance"],
                "items": [
                    {"label": translations["company_field_opening_balance"], "value": money_text(account.opening_balance)},
                    {"label": translations["company_field_current_balance"], "value": money_text(account.current_balance)},
                    {"label": translations["company_created_at"], "value": localtime(account.created_at).strftime("%d/%m/%Y %H:%M")},
                ],
            },
        ],
        "notes": account.notes,
        "edit_url_name": "tracker:company_edit_bank_account",
        "back_url_name": "tracker:company_bank_accounts",
        "delete_url_name": "tracker:company_delete_bank_account",
        "edit_label": translations["company_edit_bank_account"],
        "back_label": translations["company_bank_accounts_title"],
        "delete_label": translations["delete"],
        "delete_confirm": translations["company_delete_item_confirm"],
        "object_pk": account.pk,
    })


@login_required
def company_edit_bank_account(request, pk):
    translations = request_translations(request)
    account = get_company_resource_for_user(request, CompanyBankAccount, pk, permission="can_manage_records")
    if account is None:
        messages.info(request, translations["company_bank_account_not_available"])
        return redirect("tracker:company_bank_accounts")

    if request.method == "POST":
        form = CompanyBankAccountForm(request.POST, instance=account)
        if form.is_valid():
            form.save()
            messages.success(request, translations["company_bank_account_updated"])
            return redirect("tracker:company_bank_account_detail", pk=account.pk)
    else:
        form = CompanyBankAccountForm(instance=account)
    localize_company_form(form, translations)

    return render(request, "company_form.html", {
        "form": form,
        "profile": account.profile,
        "title": translations["company_edit_bank_account"],
        "subtitle": translations["company_bank_account_form_subtitle"],
        "icon": "account_balance",
        "submit_label": translations["save"],
        "back_url": reverse("tracker:company_bank_account_detail", args=[account.pk]),
        "company_access": company_access_context(request.user, account.profile),
    })


@login_required
@require_POST
def company_delete_bank_account(request, pk):
    translations = request_translations(request)
    account = get_company_resource_for_user(request, CompanyBankAccount, pk, permission="can_manage_records")
    if account is None:
        messages.info(request, translations["company_bank_account_not_available"])
        return redirect("tracker:company_bank_accounts")

    add_company_delete_messages(
        request,
        translations,
        *delete_company_instances([account]),
    )
    return redirect("tracker:company_bank_accounts")


@login_required
def company_counterparties(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()

    kind_values = choice_values(CompanyCounterparty.KIND_CHOICES)
    if request.method == "POST":
        if not require_company_permission(request, profile, "can_manage_records"):
            return company_permission_denied_response(request, translations)

        selected_ids = selected_company_item_ids(request)
        if request.POST.get("bulk_delete") == "1":
            if not selected_ids:
                messages.info(request, translations["company_counterparties_select_one"])
            else:
                counterparties_to_delete = list(profile.counterparties.filter(id__in=selected_ids))
                add_company_delete_messages(
                    request,
                    translations,
                    *delete_company_instances(counterparties_to_delete),
                )
            return redirect("tracker:company_counterparties")

        bulk_kind = request.POST.get("bulk_kind") or ""
        if not selected_ids:
            messages.info(request, translations["company_counterparties_select_one"])
        elif bulk_kind not in kind_values:
            messages.info(request, translations["company_counterparties_choose_action"])
        else:
            updated_count = profile.counterparties.filter(id__in=selected_ids).update(kind=bulk_kind)
            messages.success(request, translations["company_counterparties_bulk_updated"].format(count=updated_count))
        return redirect("tracker:company_counterparties")

    query = (request.GET.get("q") or "").strip()
    kind = request.GET.get("kind") or ""
    counterparties = profile.counterparties.all()
    if kind:
        counterparties = counterparties.filter(kind=kind)

    counterparty_items = [
        counterparty for counterparty in counterparties
        if query_matches(
            query,
            counterparty.name,
            counterparty.nif,
            counterparty.contact,
            counterparty.email,
            counterparty.address,
        )
    ]
    items_page = Paginator(counterparty_items, 20).get_page(request.GET.get("page", 1))
    rows = [
        {
            "pk": counterparty.pk,
            "icon": "contacts",
            "title": counterparty.name,
            "subtitle": " · ".join(filter(None, [
                counterparty.get_kind_display(),
                f"{translations['company_nif']} {counterparty.nif}" if counterparty.nif else "",
                counterparty.contact,
            ])),
            "chips": [counterparty.get_kind_display()],
            "amount": "",
        }
        for counterparty in items_page
    ]

    return render_company_management_list(request, {
        "profile": profile,
        "page_title": translations["company_counterparties_title"],
        "page_eyebrow": translations["company_entities"],
        "page_icon": "contacts",
        "items_page": items_page,
        "rows": rows,
        "query": query,
        "search_label": translations["company_counterparties_search"],
        "search_placeholder": translations["company_counterparties_search_placeholder"],
        "filters": [
            {
                "name": "kind",
                "label": translations["company_field_kind"],
                "selected": kind,
                "empty_label": translations["company_all_counterparty_kinds"],
                "options": choice_options(CompanyCounterparty.KIND_CHOICES),
            },
        ],
        "bulk_fields": [
            {
                "name": "bulk_kind",
                "label": translations["company_bulk_counterparty_kind"],
                "empty_label": translations["company_keep_counterparty_kind"],
                "options": choice_options(CompanyCounterparty.KIND_CHOICES),
            },
        ],
        "list_url_name": "tracker:company_counterparties",
        "add_url_name": "tracker:company_add_counterparty",
        "detail_url_name": "tracker:company_counterparty_detail",
        "edit_url_name": "tracker:company_edit_counterparty",
        "delete_url_name": "tracker:company_delete_counterparty",
        "add_label": translations["company_counterparty"],
        "empty_message": translations["company_no_filtered_counterparties"],
        "pagination_label": translations["company_counterparties_pagination"],
        "bulk_delete_enabled": True,
        "bulk_delete_confirm": translations["company_bulk_delete_confirm"],
        "delete_label": translations["delete"],
    })


@login_required
def company_add_counterparty(request):
    return render_company_child_form(
        request,
        CompanyCounterpartyForm,
        "company_counterparty",
        "company_counterparty_form_subtitle",
        "contacts",
        "company_counterparty_added",
        "counterparties",
    )


@login_required
def company_counterparty_detail(request, pk):
    translations = request_translations(request)
    counterparty = get_company_resource_for_user(request, CompanyCounterparty, pk)
    if counterparty is None:
        messages.info(request, translations["company_counterparty_not_available"])
        return redirect("tracker:company_counterparties")

    return render_company_management_detail(request, {
        "profile": counterparty.profile,
        "page_title": counterparty.name,
        "page_eyebrow": translations["company_counterparty_detail"],
        "page_icon": "contacts",
        "meta": [counterparty.get_kind_display()],
        "sections": [
            {
                "eyebrow": translations["company_identity"],
                "title": translations["company_counterparty_detail"],
                "items": [
                    {"label": translations["company_field_name"], "value": counterparty.name},
                    {"label": translations["company_field_kind"], "value": counterparty.get_kind_display()},
                    {"label": translations["company_field_nif"], "value": counterparty.nif},
                    {"label": translations["company_created_at"], "value": localtime(counterparty.created_at).strftime("%d/%m/%Y %H:%M")},
                ],
            },
            {
                "eyebrow": translations["company_contact"],
                "title": translations["company_related_entities"],
                "items": [
                    {"label": translations["company_field_contact"], "value": counterparty.contact},
                    {"label": translations["company_field_email"], "value": counterparty.email},
                    {"label": translations["company_field_address"], "value": counterparty.address},
                ],
            },
        ],
        "notes": counterparty.notes,
        "edit_url_name": "tracker:company_edit_counterparty",
        "back_url_name": "tracker:company_counterparties",
        "delete_url_name": "tracker:company_delete_counterparty",
        "edit_label": translations["company_edit_counterparty"],
        "back_label": translations["company_counterparties_title"],
        "delete_label": translations["delete"],
        "delete_confirm": translations["company_delete_item_confirm"],
        "object_pk": counterparty.pk,
    })


@login_required
def company_edit_counterparty(request, pk):
    translations = request_translations(request)
    counterparty = get_company_resource_for_user(request, CompanyCounterparty, pk, permission="can_manage_records")
    if counterparty is None:
        messages.info(request, translations["company_counterparty_not_available"])
        return redirect("tracker:company_counterparties")

    if request.method == "POST":
        form = CompanyCounterpartyForm(request.POST, instance=counterparty)
        if form.is_valid():
            form.save()
            messages.success(request, translations["company_counterparty_updated"])
            return redirect("tracker:company_counterparty_detail", pk=counterparty.pk)
    else:
        form = CompanyCounterpartyForm(instance=counterparty)
    localize_company_form(form, translations)

    return render(request, "company_form.html", {
        "form": form,
        "profile": counterparty.profile,
        "title": translations["company_edit_counterparty"],
        "subtitle": translations["company_counterparty_form_subtitle"],
        "icon": "contacts",
        "submit_label": translations["save"],
        "back_url": reverse("tracker:company_counterparty_detail", args=[counterparty.pk]),
        "company_access": company_access_context(request.user, counterparty.profile),
    })


@login_required
@require_POST
def company_delete_counterparty(request, pk):
    translations = request_translations(request)
    counterparty = get_company_resource_for_user(request, CompanyCounterparty, pk, permission="can_manage_records")
    if counterparty is None:
        messages.info(request, translations["company_counterparty_not_available"])
        return redirect("tracker:company_counterparties")

    add_company_delete_messages(
        request,
        translations,
        *delete_company_instances([counterparty]),
    )
    return redirect("tracker:company_counterparties")


@login_required
def company_documents(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()

    document_type_values = choice_values(CompanyDocument.DOCUMENT_TYPE_CHOICES)
    status_values = choice_values(CompanyDocument.STATUS_CHOICES)
    accounting_status_values = choice_values(CompanyDocument.ACCOUNTING_STATUS_CHOICES)
    workspace_values = choice_values(CompanyDocument.WORKSPACE_CHOICES)

    if request.method == "POST":
        if not require_company_permission(request, profile, "can_manage_documents"):
            return company_permission_denied_response(request, translations)

        if request.POST.get("create_tag") == "1":
            tag_form = CompanyDocumentTagForm(request.POST)
            if tag_form.is_valid() and profile.document_tags.filter(name=tag_form.cleaned_data["name"]).exists():
                tag_form.add_error("name", "A tag with this name already exists.")
            if tag_form.is_valid():
                tag = tag_form.save(commit=False)
                tag.profile = profile
                tag.save()
                messages.success(request, translations.get("company_document_tag_created", "Document tag created."))
            else:
                messages.error(request, translations.get("company_document_tag_invalid", "Document tag could not be created."))
            return redirect("tracker:company_documents")

        selected_ids = selected_company_item_ids(request)
        if request.POST.get("bulk_delete") == "1":
            if not selected_ids:
                messages.info(request, translations["company_documents_select_one"])
            else:
                documents_to_delete = list(profile.documents.filter(id__in=selected_ids))
                if not require_company_permission(request, profile, "can_manage_records") and any(
                    document.financial_records.exists() or document.tax_obligations.exists() for document in documents_to_delete
                ):
                    return company_permission_denied_response(request, translations)
                add_company_delete_messages(
                    request,
                    translations,
                    *delete_company_instances(documents_to_delete),
                )
            return redirect("tracker:company_documents")

        bulk_document_type = request.POST.get("bulk_document_type") or ""
        bulk_status = request.POST.get("bulk_status") or ""
        bulk_accounting_status = request.POST.get("bulk_accounting_status") or ""
        bulk_workspace = request.POST.get("bulk_workspace") or ""
        bulk_tag_id = request.POST.get("bulk_tag") or ""
        update_fields = {}

        if bulk_document_type in document_type_values:
            update_fields["document_type"] = bulk_document_type
        if bulk_status in status_values:
            update_fields["status"] = bulk_status
        if bulk_accounting_status in accounting_status_values:
            update_fields["accounting_status"] = bulk_accounting_status
        if bulk_workspace in workspace_values:
            update_fields["workspace"] = bulk_workspace
        bulk_tag = profile.document_tags.filter(pk=bulk_tag_id).first() if str(bulk_tag_id).isdigit() else None

        if not selected_ids:
            messages.info(request, translations["company_documents_select_one"])
        elif not update_fields and not bulk_tag:
            messages.info(request, translations["company_documents_choose_action"])
        else:
            selected_documents = profile.documents.filter(id__in=selected_ids)
            updated_count = selected_documents.update(**update_fields) if update_fields else selected_documents.count()
            if bulk_tag:
                for document in selected_documents:
                    document.tags.add(bulk_tag)
            messages.success(request, translations["company_documents_bulk_updated"].format(count=updated_count))
        return redirect("tracker:company_documents")

    query = (request.GET.get("q") or "").strip()
    document_type = request.GET.get("document_type") or ""
    status = request.GET.get("status") or ""
    accounting_status = request.GET.get("accounting_status") or ""
    workspace = request.GET.get("workspace") or ""
    tag_id = request.GET.get("tag") or ""
    counterparty_id = request.GET.get("counterparty") or ""
    period_start = parse_date(request.GET.get("period_start") or "")
    period_end = parse_date(request.GET.get("period_end") or "")

    documents = (
        profile.documents
        .select_related("counterparty", "uploaded_by")
        .prefetch_related("tags")
        .order_by("-issue_date", "-created_at")
    )
    if document_type:
        documents = documents.filter(document_type=document_type)
    if status:
        documents = documents.filter(status=status)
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
        if query_matches(
            query,
            document.title,
            document.category,
            document.invoice_number,
            document.extracted_supplier_nif,
            document.counterparty.name if document.counterparty else "",
            " ".join(tag.name for tag in document.tags.all()),
        )
    ]
    items_page = Paginator(document_items, 20).get_page(request.GET.get("page", 1))
    rows = [
        {
            "pk": document.pk,
            "icon": "draft",
            "title": document.title,
            "subtitle": " · ".join(filter(None, [
                document.get_document_type_display(),
                document.get_workspace_display(),
                document.category,
                document.issue_date.strftime("%d/%m/%Y") if document.issue_date else "",
                document.counterparty.name if document.counterparty else "",
                ", ".join(tag.name for tag in document.tags.all()),
            ])),
            "chips": [document.get_status_display(), document.get_accounting_status_display()],
            "amount": document_amount_text(document),
        }
        for document in items_page
    ]

    return render_company_management_list(request, {
        "profile": profile,
        "page_title": translations["company_documents_title"],
        "page_eyebrow": translations["company_document_archive"],
        "page_icon": "draft",
        "items_page": items_page,
        "rows": rows,
        "query": query,
        "search_label": translations["company_documents_search"],
        "search_placeholder": translations["company_documents_search_placeholder"],
        "filters": [
            {
                "name": "document_type",
                "label": translations["company_field_document_type"],
                "selected": document_type,
                "empty_label": translations["company_all_document_types"],
                "options": choice_options(CompanyDocument.DOCUMENT_TYPE_CHOICES),
            },
            {
                "name": "status",
                "label": translations["company_field_status"],
                "selected": status,
                "empty_label": translations["company_all_document_statuses"],
                "options": choice_options(CompanyDocument.STATUS_CHOICES),
            },
            {
                "name": "accounting_status",
                "label": translations["company_field_accounting_status"],
                "selected": accounting_status,
                "empty_label": translations["company_all_accounting_statuses"],
                "options": choice_options(CompanyDocument.ACCOUNTING_STATUS_CHOICES),
            },
            {
                "name": "workspace",
                "label": translations.get("company_field_workspace", "Workspace"),
                "selected": workspace,
                "empty_label": translations.get("company_all_workspaces", "All workspaces"),
                "options": choice_options(CompanyDocument.WORKSPACE_CHOICES),
            },
            {
                "name": "tag",
                "label": translations.get("company_field_tags", "Tags"),
                "selected": tag_id,
                "empty_label": translations.get("company_all_tags", "All tags"),
                "options": [
                    {"value": str(tag.pk), "label": tag.name}
                    for tag in profile.document_tags.all()
                ],
            },
            {
                "name": "counterparty",
                "label": translations["company_field_counterparty"],
                "selected": counterparty_id,
                "empty_label": translations.get("company_all_counterparties", "All counterparties"),
                "options": [
                    {"value": str(counterparty.pk), "label": counterparty.name}
                    for counterparty in profile.counterparties.all()
                ],
            },
        ],
        "bulk_fields": [
            {
                "name": "bulk_document_type",
                "label": translations["company_bulk_document_type"],
                "empty_label": translations["company_keep_document_type"],
                "options": choice_options(CompanyDocument.DOCUMENT_TYPE_CHOICES),
            },
            {
                "name": "bulk_status",
                "label": translations["company_field_status"],
                "empty_label": translations["company_keep_document_status"],
                "options": choice_options(CompanyDocument.STATUS_CHOICES),
            },
            {
                "name": "bulk_accounting_status",
                "label": translations["company_bulk_accounting_status"],
                "empty_label": translations["company_keep_accounting_status"],
                "options": choice_options(CompanyDocument.ACCOUNTING_STATUS_CHOICES),
            },
            {
                "name": "bulk_workspace",
                "label": translations.get("company_field_workspace", "Workspace"),
                "empty_label": translations.get("company_keep_workspace", "Keep workspace"),
                "options": choice_options(CompanyDocument.WORKSPACE_CHOICES),
            },
            {
                "name": "bulk_tag",
                "label": translations.get("company_field_tags", "Tags"),
                "empty_label": translations.get("company_add_tag_to_selection", "Add tag"),
                "options": [
                    {"value": str(tag.pk), "label": tag.name}
                    for tag in profile.document_tags.all()
                ],
            },
        ],
        "period_start": period_start,
        "period_end": period_end,
        "show_period_filters": True,
        "tag_form": CompanyDocumentTagForm(),
        "list_url_name": "tracker:company_documents",
        "add_url_name": "tracker:company_add_document",
        "detail_url_name": "tracker:company_document_detail",
        "edit_url_name": "tracker:company_edit_document",
        "delete_url_name": "tracker:company_delete_document",
        "add_label": translations["company_new_document"],
        "empty_message": translations["company_no_filtered_documents"],
        "pagination_label": translations["company_documents_pagination"],
        "bulk_delete_enabled": True,
        "bulk_delete_confirm": translations["company_bulk_delete_confirm"],
        "delete_label": translations["delete"],
    })


@login_required
def company_add_document(request):
    return render_company_child_form(
        request,
        CompanyDocumentForm,
        "company_document",
        "company_document_form_subtitle",
        "upload_file",
        "company_document_archived",
        "documents",
        scoped=True,
        uses_files=True,
        permission="can_manage_documents",
    )


@login_required
def company_document_detail(request, pk):
    translations = request_translations(request)
    document = get_company_resource_for_user(request, CompanyDocument, pk, ("counterparty", "uploaded_by"))
    if document is None:
        messages.info(request, translations["company_document_not_available"])
        return redirect("tracker:company_documents")
    document_tags = list(document.tags.all())
    linked_records = list(document.financial_records.select_related("counterparty").order_by("-issue_date")[:8])
    linked_obligations = list(document.tax_obligations.order_by("due_date")[:8])

    file_item = {"label": translations["company_field_file"], "value": os.path.basename(document.file.name) if document.file else ""}
    if document.file:
        file_item["url"] = reverse("tracker:company_document_download", args=[document.pk])
    source_url_item = {
        "label": translations.get("company_field_source_url", "Document link"),
        "value": document.source_url,
    }
    if document.source_url:
        source_url_item["url"] = document.source_url

    invoice_items = [
        {"label": translations["company_field_counterparty"], "value": document.counterparty.name if document.counterparty else translations["company_without_counterparty"]},
        {"label": translations["company_field_issue_date"], "value": document.issue_date.strftime("%d/%m/%Y") if document.issue_date else ""},
        {"label": translations["company_field_period_month"], "value": document.period_month.strftime("%m/%Y") if document.period_month else ""},
        {"label": translations["company_field_invoice_number"], "value": document.invoice_number},
        {"label": translations["company_field_extracted_supplier_nif"], "value": document.extracted_supplier_nif},
    ]
    if document_has_money_value(document) and document.extracted_total is not None:
        invoice_items.append({"label": translations["company_field_extracted_total"], "value": money_text(document.extracted_total)})

    return render_company_management_detail(request, {
        "profile": document.profile,
        "page_title": document.title,
        "page_eyebrow": translations["company_document_detail"],
        "page_icon": "draft",
        "meta": [document.get_document_type_display(), document.get_status_display(), document.get_accounting_status_display()],
        "sections": [
            {
                "eyebrow": translations["company_document_archive"],
                "title": translations["company_document_detail"],
                "items": [
                    {"label": translations["company_field_title"], "value": document.title},
                    {"label": translations["company_field_document_type"], "value": document.get_document_type_display()},
                    {"label": translations.get("company_field_workspace", "Workspace"), "value": document.get_workspace_display()},
                    {"label": translations["company_field_category"], "value": document.category},
                    {"label": translations.get("company_field_tags", "Tags"), "value": ", ".join(tag.name for tag in document_tags)},
                    file_item,
                    source_url_item,
                ],
            },
            {
                "eyebrow": translations["company_statuses"],
                "title": translations["company_payment_accounting"],
                "items": [
                    {"label": translations["company_field_status"], "value": document.get_status_display()},
                    {"label": translations["company_field_accounting_status"], "value": document.get_accounting_status_display()},
                    {"label": translations["company_uploaded_by"], "value": document.uploaded_by.username if document.uploaded_by else ""},
                    {"label": translations["company_created_at"], "value": localtime(document.created_at).strftime("%d/%m/%Y %H:%M")},
                ],
            },
            {
                "eyebrow": translations["company_invoice"],
                "title": translations["company_related_entities"],
                "items": invoice_items,
            },
            {
                "eyebrow": translations.get("company_document_links", "Links"),
                "title": translations.get("company_linked_records", "Linked movements"),
                "items": [
                    {
                        "label": translations["company_tabs_records"],
                        "value": ", ".join(record.description for record in linked_records),
                    },
                    {
                        "label": translations.get("company_tax_obligations", "Fiscal obligations"),
                        "value": ", ".join(obligation.title for obligation in linked_obligations),
                    },
                ],
            },
        ],
        "document_linking": {
            "title": translations.get("company_link_document", "Link document"),
            "record_options": profile_document_link_record_options(document.profile, document),
            "obligation_options": profile_document_link_obligation_options(document.profile, document),
            "submit_label": translations.get("company_link", "Link"),
        },
        "notes": document.notes,
        "edit_url_name": "tracker:company_edit_document",
        "back_url_name": "tracker:company_documents",
        "delete_url_name": "tracker:company_delete_document",
        "edit_label": translations["company_edit_document"],
        "back_label": translations["company_documents_title"],
        "delete_label": translations["delete"],
        "delete_confirm": translations["company_delete_item_confirm"],
        "object_pk": document.pk,
    })


def profile_document_link_record_options(profile, document):
    records = (
        profile.financial_records
        .filter(document__isnull=True)
        .order_by("-issue_date", "-created_at")[:80]
    )
    return [
        {
            "value": record.pk,
            "label": f"{record.issue_date:%d/%m/%Y} · {record.description} · {money_text(record.total_amount)}",
        }
        for record in records
    ]


def profile_document_link_obligation_options(profile, document):
    obligations = (
        profile.tax_obligations
        .filter(associated_document__isnull=True)
        .order_by("due_date")[:80]
    )
    return [
        {
            "value": obligation.pk,
            "label": f"{obligation.due_date:%d/%m/%Y} · {obligation.title}",
        }
        for obligation in obligations
    ]


@login_required
@require_POST
def company_link_document(request, pk):
    translations = request_translations(request)
    document = get_company_resource_for_user(
        request,
        CompanyDocument,
        pk,
        ("counterparty", "uploaded_by"),
        permission="can_manage_documents",
    )
    if document is None:
        messages.info(request, translations["company_document_not_available"])
        return redirect("tracker:company_documents")
    if not require_company_permission(request, document.profile, "can_manage_records"):
        return company_permission_denied_response(request, translations)

    record_id = request.POST.get("record_id") or ""
    obligation_id = request.POST.get("obligation_id") or ""
    linked = False
    if record_id.isdigit():
        record = document.profile.financial_records.filter(pk=record_id).first()
        if record:
            record.document = document
            record.save(update_fields=["document"])
            linked = True
    if obligation_id.isdigit():
        obligation = document.profile.tax_obligations.filter(pk=obligation_id).first()
        if obligation:
            obligation.associated_document = document
            obligation.save(update_fields=["associated_document"])
            linked = True
    if linked:
        messages.success(request, translations.get("company_document_linked", "Document linked."))
    else:
        messages.info(request, translations.get("company_document_link_select_target", "Choose a movement or obligation to link."))
    return redirect("tracker:company_document_detail", pk=document.pk)


@login_required
def company_edit_document(request, pk):
    translations = request_translations(request)
    document = get_company_resource_for_user(
        request,
        CompanyDocument,
        pk,
        ("counterparty", "uploaded_by"),
        permission="can_manage_documents",
    )
    if document is None:
        messages.info(request, translations["company_document_not_available"])
        return redirect("tracker:company_documents")

    profile = document.profile
    if request.method == "POST":
        form = CompanyDocumentForm(request.POST, request.FILES, profile=profile, instance=document)
        if form.is_valid():
            form.save()
            messages.success(request, translations["company_document_updated"])
            return redirect("tracker:company_document_detail", pk=document.pk)
    else:
        form = CompanyDocumentForm(profile=profile, instance=document)
    localize_company_form(form, translations)

    return render(request, "company_form.html", {
        "form": form,
        "profile": profile,
        "title": translations["company_edit_document"],
        "subtitle": translations["company_document_form_subtitle"],
        "icon": "edit_document",
        "submit_label": translations["save"],
        "back_url": reverse("tracker:company_document_detail", args=[document.pk]),
        "company_access": company_access_context(request.user, profile),
    })


@login_required
@require_POST
def company_delete_document(request, pk):
    translations = request_translations(request)
    document = get_company_resource_for_user(
        request,
        CompanyDocument,
        pk,
        ("counterparty", "uploaded_by"),
        permission="can_manage_documents",
    )
    if document is None:
        messages.info(request, translations["company_document_not_available"])
        return redirect("tracker:company_documents")
    if not require_company_permission(request, document.profile, "can_manage_records") and (
        document.financial_records.exists() or document.tax_obligations.exists()
    ):
        return company_permission_denied_response(request, translations)

    add_company_delete_messages(
        request,
        translations,
        *delete_company_instances([document]),
    )
    return redirect("tracker:company_documents")


@login_required
def company_document_download(request, pk):
    document = get_company_resource_for_user(request, CompanyDocument, pk, ("counterparty", "uploaded_by"))
    if document is None or not document.file:
        raise Http404

    filename = os.path.basename(document.file.name)
    content_type = (
        getattr(document.file.storage, "get_content_type", lambda name: None)(document.file.name)
        or mimetypes.guess_type(filename)[0]
        or "application/octet-stream"
    )
    file_handle = document.file.storage.open(document.file.name, "rb")
    return FileResponse(
        file_handle,
        as_attachment=True,
        filename=filename,
        content_type=content_type,
    )


@login_required
def company_records(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()

    payment_status_values = {value for value, _label in CompanyFinancialRecord.PAYMENT_STATUS_CHOICES}
    accounting_status_values = {value for value, _label in CompanyFinancialRecord.ACCOUNTING_STATUS_CHOICES}

    if request.method == "POST":
        if not require_company_permission(request, profile, "can_manage_records"):
            return company_permission_denied_response(request, translations)

        selected_ids = [
            int(raw_id)
            for raw_id in request.POST.getlist("record_ids")
            if str(raw_id).isdigit()
        ]
        if request.POST.get("bulk_delete") == "1":
            if not selected_ids:
                messages.info(request, translations["company_records_select_one"])
            else:
                records_to_delete = list(
                    profile.financial_records
                    .select_related("bank_account")
                    .filter(id__in=selected_ids)
                )
                if any(record.settlement_parent_id for record in records_to_delete):
                    messages.error(request, "As parcelas não podem ser eliminadas em lote. Elimine o movimento original.")
                    return redirect("tracker:company_records")
                add_company_delete_messages(
                    request,
                    translations,
                    *delete_company_instances(records_to_delete),
                )
            return redirect("tracker:company_records")

        bulk_payment_status = request.POST.get("bulk_payment_status") or ""
        bulk_accounting_status = request.POST.get("bulk_accounting_status") or ""
        update_fields = {}

        if bulk_payment_status in payment_status_values:
            update_fields["payment_status"] = bulk_payment_status
        if bulk_accounting_status in accounting_status_values:
            update_fields["accounting_status"] = bulk_accounting_status

        if not selected_ids:
            messages.info(request, translations["company_records_select_one"])
        elif not update_fields:
            messages.info(request, translations["company_records_choose_status"])
        else:
            updated_count = 0
            with db_transaction.atomic():
                locked_records = list(profile.financial_records.select_for_update().filter(id__in=selected_ids))
                if any(record.settlement_parent_id for record in locked_records):
                    messages.error(request, "As parcelas não podem ser alteradas em lote.")
                    return redirect("tracker:company_records")
                if "payment_status" in update_fields and any(
                    record.settlement_parent_id or record.payer_employee_id or record.calculation_source in {"employee_reimbursement", "employee_reimbursement_correction", "service_receipt", "qr_withholding"}
                    or (record.calculation_source == "qr_invoice" and record.withholding_amount > ZERO)
                    or record.service_receipts.filter(voided_at__isnull=True).exists()
                    or record.service_invoices.exists()
                    for record in locked_records
                ):
                    messages.error(request, "Employee expenses, reimbursements, service receipts and QR withholding movements cannot be changed through bulk payment status.")
                    return redirect("tracker:company_records")
                if "payment_status" in update_fields and any(
                    record.balance_managed and record.payment_status != update_fields["payment_status"]
                    and record.bank_statement_lines.filter(status="matched").exists()
                    for record in locked_records
                ):
                    messages.error(request, "Unmatch the bank statement before changing payment status.")
                    return redirect("tracker:company_records")
                if "payment_status" in update_fields and any(
                    record.settlement_history and record.payment_status != update_fields["payment_status"]
                    for record in locked_records
                ):
                    messages.error(request, "O estado de um movimento com pagamentos parciais não pode ser alterado em lote.")
                    return redirect("tracker:company_records")
                for record in locked_records:
                    for field_name, value in update_fields.items():
                        setattr(record, field_name, value)
                    record.save(update_fields=[*update_fields, "updated_at"])
                    sync_manual_expense_balance(record)
                    updated_count += 1
            messages.success(request, translations["company_records_bulk_updated"].format(count=updated_count))
        return redirect("tracker:company_records")

    records = (
        profile.financial_records
        .select_related("counterparty", "bank_account", "document")
        .order_by("-issue_date", "-created_at")
    )
    query = (request.GET.get("q") or "").strip()
    record_type = request.GET.get("record_type") or ""
    payment_status = request.GET.get("payment_status") or ""
    accounting_status = request.GET.get("accounting_status") or ""
    category = request.GET.get("category") or ""
    cost_center = request.GET.get("cost_center") or ""
    service_kind = request.GET.get("service_kind") or ""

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

    paginator = Paginator(records, 20)
    records_page = paginator.get_page(request.GET.get("page", 1))
    all_records = profile.financial_records.all()
    category_choices = [
        {"value": value, "label": value}
        for value in all_records.exclude(category="").values_list("category", flat=True).distinct().order_by("category")
    ]
    cost_center_choices = [
        {"value": value, "label": value}
        for value in all_records.exclude(cost_center="").values_list("cost_center", flat=True).distinct().order_by("cost_center")
    ]

    return render(request, "company_records.html", {
        "profile": profile,
        "records_page": records_page,
        "query": query,
        "selected_record_type": record_type,
        "selected_payment_status": payment_status,
        "selected_accounting_status": accounting_status,
        "selected_category": category,
        "selected_cost_center": cost_center,
        "selected_service_kind": service_kind,
        "record_type_choices": CompanyFinancialRecord.RECORD_TYPE_CHOICES,
        "payment_status_choices": CompanyFinancialRecord.PAYMENT_STATUS_CHOICES,
        "accounting_status_choices": CompanyFinancialRecord.ACCOUNTING_STATUS_CHOICES,
        "category_choices": category_choices,
        "cost_center_choices": cost_center_choices,
        "service_kind_choices": CompanyFinancialRecord.SERVICE_KIND_CHOICES,
        "page_querystring": page_querystring(request),
    })


@login_required
def company_expense_category_rules(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()

    rules = profile.expense_category_rules.order_by("-is_active", "name")
    return render(request, "company_expense_category_rules.html", {
        "profile": profile,
        "rules": rules,
    })


def render_expense_category_rule_form(request, form, title, rule=None):
    translations = request_translations(request)
    profile = get_user_company_profile(request)
    localize_company_form(form, translations)
    return render(request, "company_form.html", {
        "form": form,
        "profile": profile,
        "title": title,
        "subtitle": translations.get(
            "company_expense_category_rule_form_subtitle",
            "Define defaults that speed up repeated company expenses.",
        ),
        "icon": "category",
        "submit_label": translations["save"],
        "back_url": reverse("tracker:company_expense_category_rules"),
        "company_access": company_access_context(request.user, profile),
    })


@login_required
def company_add_expense_category_rule(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_records"):
        return company_permission_denied_response(request, translations)

    if request.method == "POST":
        form = CompanyExpenseCategoryRuleForm(request.POST, profile=profile)
        if form.is_valid() and profile.expense_category_rules.filter(name=form.cleaned_data["name"]).exists():
            form.add_error("name", "A rule with this name already exists.")
        if form.is_valid():
            rule = form.save(commit=False)
            rule.profile = profile
            rule.save()
            messages.success(request, translations.get("company_expense_category_rule_saved", "Expense category rule saved."))
            return redirect("tracker:company_expense_category_rules")
    else:
        form = CompanyExpenseCategoryRuleForm(profile=profile)
    return render_expense_category_rule_form(
        request,
        form,
        translations.get("company_new_expense_category_rule", "New expense category rule"),
    )


@login_required
def company_edit_expense_category_rule(request, pk):
    translations = request_translations(request)
    rule = get_company_resource_for_user(request, CompanyExpenseCategoryRule, pk, permission="can_manage_records")
    if rule is None:
        messages.info(request, translations.get("company_expense_category_rule_not_available", "Expense category rule not available."))
        return redirect("tracker:company_expense_category_rules")

    if request.method == "POST":
        form = CompanyExpenseCategoryRuleForm(request.POST, instance=rule, profile=rule.profile)
        if form.is_valid() and rule.profile.expense_category_rules.filter(name=form.cleaned_data["name"]).exclude(pk=rule.pk).exists():
            form.add_error("name", "A rule with this name already exists.")
        if form.is_valid():
            form.save()
            messages.success(request, translations.get("company_expense_category_rule_saved", "Expense category rule saved."))
            return redirect("tracker:company_expense_category_rules")
    else:
        form = CompanyExpenseCategoryRuleForm(instance=rule, profile=rule.profile)
    return render_expense_category_rule_form(
        request,
        form,
        translations.get("company_edit_expense_category_rule", "Edit expense category rule"),
        rule,
    )


@login_required
@require_POST
def company_delete_expense_category_rule(request, pk):
    translations = request_translations(request)
    rule = get_company_resource_for_user(request, CompanyExpenseCategoryRule, pk, permission="can_manage_records")
    if rule is None:
        messages.info(request, translations.get("company_expense_category_rule_not_available", "Expense category rule not available."))
        return redirect("tracker:company_expense_category_rules")

    rule.delete()
    messages.success(request, translations.get("company_expense_category_rule_deleted", "Expense category rule deleted."))
    return redirect("tracker:company_expense_category_rules")


@login_required
def company_add_financial_record(request):
    return render_company_child_form(
        request,
        CompanyFinancialRecordForm,
        "company_record_title",
        "company_financial_record_form_subtitle",
        "add_card",
        "company_record_registered",
        "records",
        scoped=True,
    )


@login_required
def company_scan_receipt(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_records"):
        return company_permission_denied_response(request, translations)
    if not require_company_permission(request, profile, "can_manage_documents"):
        return company_permission_denied_response(request, translations)

    if request.method == "POST":
        qr_payload = (request.POST.get("qr_payload") or "").strip()
        receipt_photo = request.FILES.get("receipt_photo")
        source_url = (request.POST.get("source_url") or "").strip()
        invoice_direction = request.POST.get("invoice_direction") or "received"
        if invoice_direction not in {"received", "issued"}:
            return HttpResponseBadRequest("Invalid invoice direction.")
        payer = request.POST.get("payer") or ""
        kind, _, payer_id = payer.partition(":")
        employee = profile.employees.filter(pk=payer_id).first() if kind == "employee" and payer_id.isdigit() else None
        account = profile.bank_accounts.filter(pk=payer_id).first() if kind == "account" and payer_id.isdigit() else None
        if payer and not (employee or account):
            messages.error(request, "Select a valid employee or company account.")
            return redirect("tracker:company_scan_receipt")
        parsed_qr = None

        if not qr_payload:
            messages.error(request, translations["company_qr_payload_required"])
        else:
            try:
                parsed_qr = parse_portuguese_fiscal_qr(qr_payload)
            except ValueError:
                messages.error(request, translations["company_qr_payload_invalid"])

        if parsed_qr and invoice_issued_by_company(parsed_qr.issuer_nif, profile.nipc):
            invoice_direction = "issued"
        if employee and invoice_direction == "issued":
            messages.error(request, translations["company_qr_issued_employee_invalid"])
            return redirect("tracker:company_scan_receipt")

        attachment_valid = bool(receipt_photo) != bool(source_url)
        if not attachment_valid:
            if receipt_photo or source_url:
                messages.error(request, translations.get("company_qr_attachment_choose_one", "Choose exactly one document link or file."))
            else:
                messages.error(request, translations.get("company_qr_attachment_required", "Attach a document link or file."))
        elif source_url:
            try:
                URLValidator(schemes=["http", "https"])(source_url)
            except ValidationError:
                attachment_valid = False
                messages.error(request, translations.get("company_qr_attachment_invalid", "Enter a valid http or https document link."))

        if parsed_qr and attachment_valid:
            from api.views import sync_company_fiscal_obligations

            issue_date = parsed_qr.issue_date or date.today()
            with db_transaction.atomic():
                fiscal_settings = get_company_fiscal_settings(profile)
                issued = invoice_direction == "issued"
                counterparty_nif = parsed_qr.buyer_nif if issued else parsed_qr.issuer_nif
                counterparty = find_company_counterparty_by_nif(profile, counterparty_nif)
                if counterparty is None and counterparty_nif:
                    counterparty = CompanyCounterparty.objects.create(
                        profile=profile,
                        kind="customer" if issued else "supplier",
                        name=translations["company_qr_customer_name" if issued else "company_qr_supplier_name"].format(nif=counterparty_nif),
                        nif=counterparty_nif,
                    )

                category = translations["company_qr_category_issued_invoice" if issued else "company_qr_category_received_invoice"]
                invoice_reference = (
                    parsed_qr.invoice_number
                    or parsed_qr.atcud
                    or parsed_qr.issuer_nif
                    or issue_date.isoformat()
                )
                document = CompanyDocument.objects.create(
                    profile=profile,
                    uploaded_by=request.user,
                    title=translations["company_qr_issued_description" if issued else "company_qr_document_title"].format(number=invoice_reference),
                    file=receipt_photo,
                    source_url=source_url,
                    document_type="issued_invoice" if issued else "received_invoice",
                    category=category,
                    counterparty=counterparty,
                    issue_date=issue_date,
                    invoice_number=parsed_qr.invoice_number,
                    extracted_supplier_nif=parsed_qr.issuer_nif,
                    extracted_total=parsed_qr.total_amount,
                    status="to_review",
                    accounting_status="to_review",
                    notes=translations["company_qr_document_note"],
                )
                record = CompanyFinancialRecord(
                    profile=profile,
                    created_by=request.user,
                    record_type="income" if issued else "expense",
                    description=translations["company_qr_issued_description" if issued else "company_qr_record_description"].format(number=invoice_reference),
                    counterparty=counterparty,
                    issue_date=issue_date,
                    due_date=issue_date,
                    payment_date=issue_date,
                    amount_without_vat=parsed_qr.amount_without_vat,
                    vat_amount=parsed_qr.vat_amount,
                    withholding_amount=parsed_qr.withholding_amount,
                    total_amount=parsed_qr.total_amount - parsed_qr.withholding_amount,
                    category=category,
                    service_kind="operational",
                    is_medical_act=False,
                    vat_treatment=infer_vat_treatment(parsed_qr.vat_rate, "operational"),
                    invoice_number=parsed_qr.invoice_number,
                    series=qr_invoice_series(parsed_qr.invoice_number),
                    payment_method=qr_payment_method_label(translations, parsed_qr.payment_method_code),
                    payer_employee=employee,
                    bank_account=account,
                    document=document,
                    payment_status="paid",
                    accounting_status="to_review",
                    calculation_source="qr_invoice",
                    fiscal_breakdown=calculate_transaction_breakdown(
                        record_type="income" if issued else "expense",
                        amount_without_vat=parsed_qr.amount_without_vat,
                        vat_rate=parsed_qr.vat_rate,
                        withholding_rate=infer_vat_rate(parsed_qr.amount_without_vat, parsed_qr.withholding_amount),
                        withholding_amount=parsed_qr.withholding_amount,
                        vat_treatment=infer_vat_treatment(parsed_qr.vat_rate, "operational"),
                        service_kind="operational",
                        settings=fiscal_settings,
                    ),
                    notes=translations["company_qr_record_note"].format(
                        supplier_nif=parsed_qr.issuer_nif or "-",
                        buyer_nif=parsed_qr.buyer_nif or "-",
                        atcud=parsed_qr.atcud or "-",
                        payment_iban=parsed_qr.payment_iban or "-",
                    ),
                )
                save_manual_expense(record, creating=True)
                sync_company_fiscal_obligations(profile, fiscal_settings, issue_date.year, issue_date.month)
            messages.success(request, translations["company_qr_record_created"])
            return redirect("tracker:company_record_detail", pk=record.pk)

    return render(request, "company_receipt_scan.html", {
        "profile": profile,
        "employees": profile.employees.all(),
        "bank_accounts": profile.bank_accounts.all(),
    })


@login_required
def company_record_detail(request, pk):
    translations = request_translations(request)
    record = get_company_financial_record_for_user(request, pk)
    if record is None:
        messages.info(request, translations["company_record_not_available"])
        return redirect("tracker:company_records")

    from .reimbursements import reimbursement_total

    reimbursed = reimbursement_total(record) if record.payer_employee_id else ZERO
    return render(request, "company_record_detail.html", {
        "record": record,
        "profile": record.profile,
        "missing_document": company_missing_document_records(record.profile).filter(pk=record.pk).exists(),
        "reimbursement_outstanding": record.total_amount - reimbursed,
        "reimbursement_payments": record.reimbursements.select_related("bank_account", "created_by", "correction__created_by"),
        "reimbursement_request_key": uuid.uuid4(),
        "today": now().date(),
        "record_history": record.profile.record_audit.filter(record_id=record.pk).select_related("actor")[:100],
    })


@login_required
@require_POST
def company_reimburse_expense(request, pk):
    from .reimbursements import record_reimbursement

    profile = get_user_company_profile(request, "can_manage_records")
    if profile is None or not require_company_permission(request, profile, "can_manage_records"):
        return HttpResponseForbidden()
    try:
        reimbursement, form = record_reimbursement(profile, pk, request.user, request.POST)
    except ValidationError as error:
        messages.error(request, "; ".join(error.messages))
    else:
        if reimbursement is None:
            messages.error(request, "; ".join(form.errors.get_json_data()[key][0]["message"] for key in form.errors))
        else:
            messages.success(request, "Reimbursement recorded.")
    return redirect("tracker:company_record_detail", pk=pk)


@login_required
@require_POST
def company_correct_reimbursement(request, pk, reimbursement_id):
    from .reimbursements import correct_reimbursement

    profile = get_user_company_profile(request, "can_manage_records")
    if profile is None or not require_company_permission(request, profile, "can_manage_records"):
        return HttpResponseForbidden()
    try:
        correct_reimbursement(profile, pk, reimbursement_id, request.user, request.POST.get("reason"))
    except ValidationError as error:
        messages.error(request, "; ".join(error.messages))
    else:
        messages.success(request, "Reimbursement corrected.")
    return redirect("tracker:company_record_detail", pk=pk)


@login_required
def company_edit_financial_record(request, pk):
    translations = request_translations(request)
    record = get_company_financial_record_for_user(request, pk, permission="can_manage_records")
    if record is None:
        messages.info(request, translations["company_record_not_available"])
        return redirect("tracker:company_records")

    profile = record.profile
    if request.method == "POST":
        from api.views import sync_company_fiscal_obligations

        with db_transaction.atomic():
            record = profile.financial_records.select_for_update().get(pk=record.pk)
            original_issue_date = record.issue_date
            original_payment_date = record.payment_date
            form = CompanyFinancialRecordForm(request.POST, profile=profile, instance=record)
            if form.is_valid():
                try:
                    save_manual_expense(form.save(commit=False))
                except ValidationError as error:
                    form.add_error(None, error)
                else:
                    settings = get_company_fiscal_settings(profile)
                    sync_company_fiscal_obligations(profile, settings, record.issue_date.year, record.issue_date.month)
                    if (original_issue_date.year, original_issue_date.month) != (record.issue_date.year, record.issue_date.month):
                        sync_company_fiscal_obligations(profile, settings, original_issue_date.year, original_issue_date.month)
                    if record.calculation_source == "qr_invoice":
                        for period in {(value.year, value.month) for value in (original_payment_date, record.payment_date) if value}:
                            sync_company_fiscal_obligations(profile, settings, *period)
                    messages.success(request, translations["company_record_updated"])
                    return redirect("tracker:company_record_detail", pk=record.pk)
    else:
        form = CompanyFinancialRecordForm(profile=profile, instance=record)
    localize_company_form(form, translations)

    return render(request, "company_form.html", {
        "form": form,
        "profile": profile,
        "title": translations["company_edit_record"],
        "subtitle": translations["company_financial_record_form_subtitle"],
        "icon": "edit_note",
        "submit_label": translations["save"],
        "back_url": reverse("tracker:company_record_detail", args=[record.pk]),
        "company_access": company_access_context(request.user, profile),
    })


@login_required
@require_POST
def company_delete_financial_record(request, pk):
    translations = request_translations(request)
    record = get_company_financial_record_for_user(request, pk, permission="can_manage_records")
    if record is None:
        messages.info(request, translations["company_record_not_available"])
        return redirect("tracker:company_records")

    add_company_delete_messages(
        request,
        translations,
        *delete_company_instances([record]),
    )
    return redirect("tracker:company_records")


@login_required
def company_add_tax_obligation(request):
    return render_company_child_form(
        request,
        CompanyTaxObligationForm,
        "company_tax_obligation_title",
        "company_tax_obligation_form_subtitle",
        "event_upcoming",
        "company_obligation_added",
        "obligations",
        scoped=True,
    )


@login_required
def company_edit_tax_obligation(request, pk):
    translations = request_translations(request)
    obligation = get_company_obligation_for_user(request, pk, permission="can_manage_records")
    if obligation is None:
        profile = get_user_company_profile(request)
        if profile is None:
            messages.info(request, translations["company_create_profile_first"])
            return redirect_to_company_setup()
        messages.info(request, translations["company_obligation_not_available"])
        return redirect(f"{reverse('tracker:company_dashboard')}#obligations")

    profile = obligation.profile
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()

    if request.method == "POST":
        form = CompanyTaxObligationForm(request.POST, profile=profile, instance=obligation)
        if form.is_valid():
            obligation = form.save()
            if obligation.status == "paid" and (obligation.final_amount or obligation.estimated_amount):
                from api.views import pay_company_tax_obligation

                pay_company_tax_obligation(
                    profile,
                    obligation,
                    created_by=request.user,
                    translations=translations,
                )
            ensure_next_recurring_obligation(obligation)
            messages.success(request, translations["company_obligation_updated"])
            return redirect(f"{reverse('tracker:company_dashboard')}#obligations")
    else:
        form = CompanyTaxObligationForm(profile=profile, instance=obligation)
    localize_company_form(form, translations)

    return render(request, "company_form.html", {
        "form": form,
        "profile": profile,
        "title": translations["company_edit_obligation"],
        "subtitle": translations["company_tax_obligation_form_subtitle"],
        "icon": "edit_calendar",
        "submit_label": translations["save"],
        "back_url": f"{reverse('tracker:company_dashboard')}#obligations",
        "company_access": company_access_context(request.user, profile),
    })


@login_required
@require_POST
def company_delete_tax_obligation(request, pk):
    translations = request_translations(request)
    obligation = get_company_obligation_for_user(request, pk, permission="can_manage_records")
    if obligation is None:
        profile = get_user_company_profile(request)
        if profile is None:
            messages.info(request, translations["company_create_profile_first"])
            return redirect_to_company_setup()
        messages.info(request, translations["company_obligation_not_available"])
        return redirect(f"{reverse('tracker:company_dashboard')}#obligations")

    profile = obligation.profile
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()

    obligation.delete()
    messages.success(request, translations["company_obligation_deleted"])
    return redirect(f"{reverse('tracker:company_dashboard')}#obligations")


@login_required
def company_fiscal_settings(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_profile"):
        return company_permission_denied_response(request, translations)

    fiscal_settings = get_company_fiscal_settings(profile)
    if request.method == "POST":
        form = CompanyFiscalSettingsForm(request.POST, instance=fiscal_settings)
        if form.is_valid():
            form.save()
            messages.success(request, translations["company_fiscal_settings_saved"])
            return redirect("tracker:company_fiscal_settings")
    else:
        form = CompanyFiscalSettingsForm(instance=fiscal_settings)
    localize_company_form(form, translations)

    return render(request, "company_fiscal_settings.html", {
        "profile": profile,
        "form": form,
        "fiscal_context": build_fiscal_settings_context(profile, fiscal_settings, translations),
        "company_access": company_access_context(request.user, profile),
    })


def company_member_name(user):
    return user.get_full_name() or user.username


def company_member_permission_labels(membership, translations):
    labels = []
    permission_labels = {
        "can_manage_members": translations.get("company_permission_manage_members", "Manage members"),
        "can_manage_profile": translations.get("company_permission_manage_profile", "Manage profile"),
        "can_manage_records": translations.get("company_permission_manage_records", "Manage records"),
        "can_manage_documents": translations.get("company_permission_manage_documents", "Manage documents"),
        "can_manage_payroll": translations.get("company_permission_manage_payroll", "Manage payroll"),
        "can_view_reports": translations.get("company_permission_view_reports", "View reports"),
    }
    for field_name in CompanyMembership.PERMISSION_FIELDS:
        if getattr(membership, field_name):
            labels.append(permission_labels[field_name])
    return labels or [translations.get("company_permissions_none", "No extra permissions")]


@login_required
def company_members(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_members"):
        return company_permission_denied_response(request, translations)

    role_values = choice_values(CompanyMembership.ROLE_CHOICES)
    if request.method == "POST":
        selected_ids = selected_company_item_ids(request)
        selected_memberships = profile.memberships.filter(id__in=selected_ids)

        if request.POST.get("bulk_delete") == "1":
            if not selected_ids:
                messages.info(request, translations.get("company_members_select_one", "Select at least one member."))
            else:
                deleted_count, _ = selected_memberships.exclude(user=request.user).delete()
                if deleted_count:
                    messages.success(request, translations.get("company_members_deleted", "{count} member(s) removed.").format(count=deleted_count))
                if selected_memberships.filter(user=request.user).exists():
                    messages.info(request, translations.get("company_member_cannot_remove_self", "You cannot remove your own company access."))
            return redirect("tracker:company_members")

        bulk_role = request.POST.get("bulk_access_role") or ""
        bulk_is_active = request.POST.get("bulk_is_active") or ""
        update_fields = {}

        if bulk_role in role_values:
            update_fields["access_role"] = bulk_role
            update_fields.update(CompanyMembership.permission_defaults_for_role(bulk_role))
        if bulk_is_active in {"true", "false"}:
            update_fields["is_active"] = bulk_is_active == "true"

        if not selected_ids:
            messages.info(request, translations.get("company_members_select_one", "Select at least one member."))
        elif not update_fields:
            messages.info(request, translations.get("company_members_choose_action", "Choose an action to update members."))
        else:
            updated_count = selected_memberships.exclude(user=request.user).update(**update_fields)
            messages.success(request, translations.get("company_members_bulk_updated", "{count} member(s) updated.").format(count=updated_count))
            if selected_memberships.filter(user=request.user).exists():
                messages.info(request, translations.get("company_member_cannot_update_self", "Your own access was left unchanged."))
        return redirect("tracker:company_members")

    query = (request.GET.get("q") or "").strip()
    role = request.GET.get("access_role") or ""
    active_status = request.GET.get("active_status") or ""
    memberships = (
        profile.memberships
        .select_related("user", "employee", "added_by")
        .order_by("-is_active", "access_role", "user__username")
    )
    if role:
        memberships = memberships.filter(access_role=role)
    if active_status == "active":
        memberships = memberships.filter(is_active=True)
    elif active_status == "inactive":
        memberships = memberships.filter(is_active=False)

    member_items = [
        membership for membership in memberships
        if query_matches(
            query,
            membership.user.username,
            membership.user.email,
            company_member_name(membership.user),
            membership.employee.name if membership.employee else "",
        )
    ]
    items_page = Paginator(member_items, 20).get_page(request.GET.get("page", 1))
    rows = [
        {
            "pk": membership.pk,
            "icon": "manage_accounts",
            "title": company_member_name(membership.user),
            "subtitle": " · ".join(filter(None, [
                membership.user.username,
                membership.user.email,
                str(membership.employee) if membership.employee else translations.get("company_member_no_employee", "No employee record"),
            ])),
            "chips": [
                membership.get_access_role_display(),
                translations["company_active"] if membership.is_active else translations["company_inactive"],
                *company_member_permission_labels(membership, translations)[:2],
            ],
            "amount": "",
        }
        for membership in items_page
    ]

    return render_company_management_list(request, {
        "profile": profile,
        "page_title": translations.get("company_members_title", "Company users"),
        "page_eyebrow": translations.get("company_access", "Access"),
        "page_icon": "manage_accounts",
        "items_page": items_page,
        "rows": rows,
        "query": query,
        "search_label": translations.get("company_members_search", "Search users"),
        "search_placeholder": translations.get("company_members_search_placeholder", "Name, username, email or employee"),
        "filters": [
            {
                "name": "access_role",
                "label": translations.get("company_field_access_role", "Access role"),
                "selected": role,
                "empty_label": translations.get("company_all_access_roles", "All access roles"),
                "options": choice_options(CompanyMembership.ROLE_CHOICES),
            },
            {
                "name": "active_status",
                "label": translations["company_active_status"],
                "selected": active_status,
                "empty_label": translations["company_all_activity_statuses"],
                "options": [
                    {"value": "active", "label": translations["company_active"]},
                    {"value": "inactive", "label": translations["company_inactive"]},
                ],
            },
        ],
        "bulk_fields": [
            {
                "name": "bulk_access_role",
                "label": translations.get("company_bulk_access_role", "Access role"),
                "empty_label": translations.get("company_keep_access_role", "Keep role"),
                "options": choice_options(CompanyMembership.ROLE_CHOICES),
            },
            {
                "name": "bulk_is_active",
                "label": translations["company_bulk_active_state"],
                "empty_label": translations["company_keep_active_state"],
                "options": boolean_options(translations),
            },
        ],
        "list_url_name": "tracker:company_members",
        "add_url_name": "tracker:company_add_member",
        "detail_url_name": "tracker:company_member_detail",
        "edit_url_name": "tracker:company_edit_member",
        "delete_url_name": "tracker:company_delete_member",
        "add_label": translations.get("company_add_member", "Add user"),
        "empty_message": translations.get("company_no_filtered_members", "No users for these filters"),
        "pagination_label": translations.get("company_members_pagination", "Company users pagination"),
        "bulk_delete_enabled": True,
        "bulk_delete_confirm": translations["company_bulk_delete_confirm"],
        "delete_label": translations["delete"],
    })


def render_company_member_form(request, form, profile, title):
    translations = request_translations(request)
    localize_company_form(form, translations)
    return render(request, "company_member_form.html", {
        "form": form,
        "profile": profile,
        "title": title,
        "subtitle": translations.get("company_member_form_subtitle", "Send a company access request to an existing XPense user."),
        "icon": "manage_accounts",
        "submit_label": translations["save"],
        "back_url": reverse("tracker:company_members"),
        "role_permission_defaults": CompanyMembership.ROLE_PERMISSION_DEFAULTS,
        "company_access": company_access_context(request.user, profile),
    })


@login_required
def company_add_member(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_members"):
        return company_permission_denied_response(request, translations)

    if request.method == "POST":
        form = CompanyMembershipInvitationForm(request.POST, profile=profile, invited_by=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, translations.get("company_member_invitation_sent", "Company access request sent."))
            return redirect("tracker:company_members")
    else:
        form = CompanyMembershipInvitationForm(profile=profile, invited_by=request.user)
    return render_company_member_form(
        request,
        form,
        profile,
        translations.get("company_add_member", "Add user"),
    )


@login_required
def company_member_detail(request, pk):
    translations = request_translations(request)
    membership = get_company_resource_for_user(
        request,
        CompanyMembership,
        pk,
        ("user", "employee", "added_by"),
        permission="can_manage_members",
    )
    if membership is None:
        messages.info(request, translations.get("company_member_not_available", "Company user not available."))
        return redirect("tracker:company_members")

    return render_company_management_detail(request, {
        "profile": membership.profile,
        "page_title": company_member_name(membership.user),
        "page_eyebrow": translations.get("company_member_detail", "User access detail"),
        "page_icon": "manage_accounts",
        "meta": [
            membership.get_access_role_display(),
            translations["company_active"] if membership.is_active else translations["company_inactive"],
        ],
        "sections": [
            {
                "eyebrow": translations["company_identity"],
                "title": translations.get("company_member_detail", "User access detail"),
                "items": [
                    {"label": translations.get("company_field_user", "App user"), "value": membership.user.username},
                    {"label": translations.get("company_field_email", "Email"), "value": membership.user.email},
                    {"label": translations.get("company_field_employee", "Employee"), "value": membership.employee.name if membership.employee else ""},
                    {"label": translations["company_created_at"], "value": localtime(membership.created_at).strftime("%d/%m/%Y %H:%M")},
                ],
            },
            {
                "eyebrow": translations.get("company_access", "Access"),
                "title": translations.get("company_permissions", "Permissions"),
                "items": [
                    {"label": translations.get("company_field_access_role", "Access role"), "value": membership.get_access_role_display()},
                    {"label": translations.get("company_permissions", "Permissions"), "value": ", ".join(company_member_permission_labels(membership, translations))},
                    {"label": translations.get("company_field_is_active", "Active"), "value": translations["yes"] if membership.is_active else translations["no"]},
                    {"label": translations.get("company_added_by", "Added by"), "value": membership.added_by.username if membership.added_by else ""},
                ],
            },
        ],
        "notes": membership.notes,
        "edit_url_name": "tracker:company_edit_member",
        "back_url_name": "tracker:company_members",
        "delete_url_name": "tracker:company_delete_member",
        "edit_label": translations.get("company_edit_member", "Edit user access"),
        "back_label": translations.get("company_members_title", "Company users"),
        "delete_label": translations["delete"],
        "delete_confirm": translations.get("company_delete_member_confirm", "Remove this user's company access?"),
        "object_pk": membership.pk,
    })


@login_required
def company_edit_member(request, pk):
    translations = request_translations(request)
    membership = get_company_resource_for_user(
        request,
        CompanyMembership,
        pk,
        ("user", "employee", "added_by"),
        permission="can_manage_members",
    )
    if membership is None:
        messages.info(request, translations.get("company_member_not_available", "Company user not available."))
        return redirect("tracker:company_members")

    if request.method == "POST":
        form = CompanyMembershipForm(request.POST, profile=membership.profile, instance=membership)
        if form.is_valid():
            membership = form.save()
            messages.success(request, translations.get("company_member_updated", "Company user updated."))
            return redirect("tracker:company_member_detail", pk=membership.pk)
    else:
        form = CompanyMembershipForm(profile=membership.profile, instance=membership)
    return render_company_member_form(
        request,
        form,
        membership.profile,
        translations.get("company_edit_member", "Edit user access"),
    )


@login_required
@require_POST
def company_delete_member(request, pk):
    translations = request_translations(request)
    membership = get_company_resource_for_user(
        request,
        CompanyMembership,
        pk,
        ("user", "employee", "added_by"),
        permission="can_manage_members",
    )
    if membership is None:
        messages.info(request, translations.get("company_member_not_available", "Company user not available."))
        return redirect("tracker:company_members")
    if membership.user_id == request.user.id:
        messages.info(request, translations.get("company_member_cannot_remove_self", "You cannot remove your own company access."))
        return redirect("tracker:company_member_detail", pk=membership.pk)

    membership.delete()
    messages.success(request, translations.get("company_member_deleted", "Company user removed."))
    return redirect("tracker:company_members")


@login_required
def company_employees(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_payroll"):
        return company_permission_denied_response(request, translations)

    role_values = choice_values(CompanyEmployee.ROLE_CHOICES)
    if request.method == "POST":
        selected_ids = selected_company_item_ids(request)
        if request.POST.get("bulk_delete") == "1":
            if not selected_ids:
                messages.info(request, translations["company_employees_select_one"])
            else:
                employees_to_delete = list(profile.employees.filter(id__in=selected_ids))
                add_company_delete_messages(
                    request,
                    translations,
                    *delete_company_instances(employees_to_delete),
                )
            return redirect("tracker:company_employees")

        bulk_role = request.POST.get("bulk_role") or ""
        bulk_is_active = request.POST.get("bulk_is_active") or ""
        update_fields = {}

        if bulk_role in role_values:
            update_fields["role"] = bulk_role
        if bulk_is_active in {"true", "false"}:
            update_fields["is_active"] = bulk_is_active == "true"

        if not selected_ids:
            messages.info(request, translations["company_employees_select_one"])
        elif not update_fields:
            messages.info(request, translations["company_employees_choose_action"])
        else:
            updated_count = profile.employees.filter(id__in=selected_ids).update(**update_fields)
            messages.success(request, translations["company_employees_bulk_updated"].format(count=updated_count))
        return redirect("tracker:company_employees")

    query = (request.GET.get("q") or "").strip()
    role = request.GET.get("role") or ""
    active_status = request.GET.get("active_status") or ""
    employees = profile.employees.select_related("user")
    if role:
        employees = employees.filter(role=role)
    if active_status == "active":
        employees = employees.filter(is_active=True)
    elif active_status == "inactive":
        employees = employees.filter(is_active=False)

    employee_items = [
        employee for employee in employees
        if query_matches(
            query,
            employee.name,
            employee.nif,
            employee.niss,
            employee.contract_type,
            employee.user.username if employee.user else "",
            employee.user.email if employee.user else "",
        )
    ]
    items_page = Paginator(employee_items, 20).get_page(request.GET.get("page", 1))
    rows = [
        {
            "pk": employee.pk,
            "icon": "badge",
            "title": employee.name,
            "subtitle": " · ".join(filter(None, [
                employee.get_role_display(),
                employee.contract_type,
                employee.user.username if employee.user else "",
                f"{translations['company_nif']} {employee.nif}" if employee.nif else "",
            ])),
            "chips": [translations["company_active"] if employee.is_active else translations["company_inactive"]],
            "amount": money_text(employee.default_gross_salary),
        }
        for employee in items_page
    ]

    return render_company_management_list(request, {
        "profile": profile,
        "page_title": translations["company_employees_title"],
        "page_eyebrow": translations["company_resources"],
        "page_icon": "badge",
        "items_page": items_page,
        "rows": rows,
        "query": query,
        "search_label": translations["company_employees_search"],
        "search_placeholder": translations["company_employees_search_placeholder"],
        "filters": [
            {
                "name": "role",
                "label": translations["company_field_role"],
                "selected": role,
                "empty_label": translations["company_all_roles"],
                "options": choice_options(CompanyEmployee.ROLE_CHOICES),
            },
            {
                "name": "active_status",
                "label": translations["company_active_status"],
                "selected": active_status,
                "empty_label": translations["company_all_activity_statuses"],
                "options": [
                    {"value": "active", "label": translations["company_active"]},
                    {"value": "inactive", "label": translations["company_inactive"]},
                ],
            },
        ],
        "bulk_fields": [
            {
                "name": "bulk_role",
                "label": translations["company_bulk_role"],
                "empty_label": translations["company_keep_role"],
                "options": choice_options(CompanyEmployee.ROLE_CHOICES),
            },
            {
                "name": "bulk_is_active",
                "label": translations["company_bulk_active_state"],
                "empty_label": translations["company_keep_active_state"],
                "options": boolean_options(translations),
            },
        ],
        "list_url_name": "tracker:company_employees",
        "add_url_name": "tracker:company_add_employee",
        "detail_url_name": "tracker:company_employee_detail",
        "edit_url_name": "tracker:company_edit_employee",
        "delete_url_name": "tracker:company_delete_employee",
        "add_label": translations["company_employee"],
        "empty_message": translations["company_no_filtered_employees"],
        "pagination_label": translations["company_employees_pagination"],
        "bulk_delete_enabled": True,
        "bulk_delete_confirm": translations["company_bulk_delete_confirm"],
        "delete_label": translations["delete"],
    })


@login_required
def company_add_employee(request):
    return render_company_child_form(
        request,
        CompanyEmployeeForm,
        "company_employee_collaborator",
        "company_employee_form_subtitle",
        "badge",
        "company_employee_added",
        "employees",
        permission="can_manage_payroll",
    )


@login_required
def company_employee_detail(request, pk):
    translations = request_translations(request)
    employee = get_company_resource_for_user(request, CompanyEmployee, pk, ("user",), permission="can_manage_payroll")
    if employee is None:
        messages.info(request, translations["company_employee_not_available"])
        return redirect("tracker:company_employees")

    return render_company_management_detail(request, {
        "profile": employee.profile,
        "page_title": employee.name,
        "page_eyebrow": translations["company_employee_detail"],
        "page_icon": "badge",
        "meta": [
            employee.get_role_display(),
            translations["company_active"] if employee.is_active else translations["company_inactive"],
        ],
        "sections": [
            {
                "eyebrow": translations["company_identity"],
                "title": translations["company_employee_detail"],
                "items": [
                    {"label": translations["company_field_name"], "value": employee.name},
                    {"label": translations.get("company_field_user", "App user"), "value": employee.user.username if employee.user else ""},
                    {"label": translations["company_field_nif"], "value": employee.nif},
                    {"label": translations["company_field_niss"], "value": employee.niss},
                    {"label": translations["company_created_at"], "value": localtime(employee.created_at).strftime("%d/%m/%Y %H:%M")},
                ],
            },
            {
                "eyebrow": translations["company_resources"],
                "title": translations["company_resource_state"],
                "items": [
                    {"label": translations["company_field_role"], "value": employee.get_role_display()},
                    {"label": translations["company_field_contract_type"], "value": employee.contract_type},
                    {"label": translations["company_field_default_gross_salary"], "value": money_text(employee.default_gross_salary)},
                    {"label": translations["company_field_is_active"], "value": translations["yes"] if employee.is_active else translations["no"]},
                ],
            },
        ],
        "notes": employee.notes,
        "edit_url_name": "tracker:company_edit_employee",
        "back_url_name": "tracker:company_employees",
        "delete_url_name": "tracker:company_delete_employee",
        "edit_label": translations["company_edit_employee"],
        "back_label": translations["company_employees_title"],
        "delete_label": translations["delete"],
        "delete_confirm": translations["company_delete_item_confirm"],
        "object_pk": employee.pk,
    })


@login_required
def company_edit_employee(request, pk):
    translations = request_translations(request)
    employee = get_company_resource_for_user(request, CompanyEmployee, pk, permission="can_manage_payroll")
    if employee is None:
        messages.info(request, translations["company_employee_not_available"])
        return redirect("tracker:company_employees")

    if request.method == "POST":
        form = CompanyEmployeeForm(request.POST, instance=employee)
        if form.is_valid():
            form.save()
            messages.success(request, translations["company_employee_updated"])
            return redirect("tracker:company_employee_detail", pk=employee.pk)
    else:
        form = CompanyEmployeeForm(instance=employee)
    localize_company_form(form, translations)

    return render(request, "company_form.html", {
        "form": form,
        "profile": employee.profile,
        "title": translations["company_edit_employee"],
        "subtitle": translations["company_employee_form_subtitle"],
        "icon": "badge",
        "submit_label": translations["save"],
        "back_url": reverse("tracker:company_employee_detail", args=[employee.pk]),
        "company_access": company_access_context(request.user, employee.profile),
    })


@login_required
@require_POST
def company_delete_employee(request, pk):
    translations = request_translations(request)
    employee = get_company_resource_for_user(request, CompanyEmployee, pk, permission="can_manage_payroll")
    if employee is None:
        messages.info(request, translations["company_employee_not_available"])
        return redirect("tracker:company_employees")

    add_company_delete_messages(
        request,
        translations,
        *delete_company_instances([employee]),
    )
    return redirect("tracker:company_employees")


@login_required
def company_vehicles(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_payroll"):
        return company_permission_denied_response(request, translations)

    ownership_values = choice_values(CompanyVehicle.OWNERSHIP_CHOICES)
    if request.method == "POST":
        selected_ids = selected_company_item_ids(request)
        if request.POST.get("bulk_delete") == "1":
            if not selected_ids:
                messages.info(request, translations["company_vehicles_select_one"])
            else:
                vehicles_to_delete = list(profile.vehicles.filter(id__in=selected_ids))
                add_company_delete_messages(
                    request,
                    translations,
                    *delete_company_instances(vehicles_to_delete),
                )
            return redirect("tracker:company_vehicles")

        bulk_ownership = request.POST.get("bulk_ownership") or ""
        bulk_is_active = request.POST.get("bulk_is_active") or ""
        update_fields = {}

        if bulk_ownership in ownership_values:
            update_fields["ownership"] = bulk_ownership
        if bulk_is_active in {"true", "false"}:
            update_fields["is_active"] = bulk_is_active == "true"

        if not selected_ids:
            messages.info(request, translations["company_vehicles_select_one"])
        elif not update_fields:
            messages.info(request, translations["company_vehicles_choose_action"])
        else:
            updated_count = profile.vehicles.filter(id__in=selected_ids).update(**update_fields)
            messages.success(request, translations["company_vehicles_bulk_updated"].format(count=updated_count))
        return redirect("tracker:company_vehicles")

    query = (request.GET.get("q") or "").strip()
    ownership = request.GET.get("ownership") or ""
    active_status = request.GET.get("active_status") or ""
    vehicles = profile.vehicles.all()
    if ownership:
        vehicles = vehicles.filter(ownership=ownership)
    if active_status == "active":
        vehicles = vehicles.filter(is_active=True)
    elif active_status == "inactive":
        vehicles = vehicles.filter(is_active=False)

    vehicle_items = [
        vehicle for vehicle in vehicles
        if query_matches(query, vehicle.label, vehicle.plate, vehicle.notes)
    ]
    items_page = Paginator(vehicle_items, 20).get_page(request.GET.get("page", 1))
    rows = [
        {
            "pk": vehicle.pk,
            "icon": "directions_car",
            "title": vehicle.label,
            "subtitle": " · ".join(filter(None, [
                vehicle.get_ownership_display(),
                vehicle.plate,
            ])),
            "chips": [translations["company_active"] if vehicle.is_active else translations["company_inactive"]],
            "amount": f"{vehicle.default_rate_per_km:.4f} €/km" if vehicle.default_rate_per_km is not None else "",
        }
        for vehicle in items_page
    ]

    return render_company_management_list(request, {
        "profile": profile,
        "page_title": translations["company_vehicles_title"],
        "page_eyebrow": translations["company_resources"],
        "page_icon": "directions_car",
        "items_page": items_page,
        "rows": rows,
        "query": query,
        "search_label": translations["company_vehicles_search"],
        "search_placeholder": translations["company_vehicles_search_placeholder"],
        "filters": [
            {
                "name": "ownership",
                "label": translations["company_field_ownership"],
                "selected": ownership,
                "empty_label": translations["company_all_ownerships"],
                "options": choice_options(CompanyVehicle.OWNERSHIP_CHOICES),
            },
            {
                "name": "active_status",
                "label": translations["company_active_status"],
                "selected": active_status,
                "empty_label": translations["company_all_activity_statuses"],
                "options": [
                    {"value": "active", "label": translations["company_active"]},
                    {"value": "inactive", "label": translations["company_inactive"]},
                ],
            },
        ],
        "bulk_fields": [
            {
                "name": "bulk_ownership",
                "label": translations["company_bulk_ownership"],
                "empty_label": translations["company_keep_ownership"],
                "options": choice_options(CompanyVehicle.OWNERSHIP_CHOICES),
            },
            {
                "name": "bulk_is_active",
                "label": translations["company_bulk_active_state"],
                "empty_label": translations["company_keep_active_state"],
                "options": boolean_options(translations),
            },
        ],
        "list_url_name": "tracker:company_vehicles",
        "add_url_name": "tracker:company_add_vehicle",
        "detail_url_name": "tracker:company_vehicle_detail",
        "edit_url_name": "tracker:company_edit_vehicle",
        "delete_url_name": "tracker:company_delete_vehicle",
        "add_label": translations["company_vehicle"],
        "empty_message": translations["company_no_filtered_vehicles"],
        "pagination_label": translations["company_vehicles_pagination"],
        "bulk_delete_enabled": True,
        "bulk_delete_confirm": translations["company_bulk_delete_confirm"],
        "delete_label": translations["delete"],
    })


@login_required
def company_add_vehicle(request):
    return render_company_child_form(
        request,
        CompanyVehicleForm,
        "company_vehicle",
        "company_vehicle_form_subtitle",
        "directions_car",
        "company_vehicle_added",
        "vehicles",
        permission="can_manage_payroll",
    )


@login_required
def company_vehicle_detail(request, pk):
    translations = request_translations(request)
    vehicle = get_company_resource_for_user(request, CompanyVehicle, pk, permission="can_manage_payroll")
    if vehicle is None:
        messages.info(request, translations["company_vehicle_not_available"])
        return redirect("tracker:company_vehicles")

    return render_company_management_detail(request, {
        "profile": vehicle.profile,
        "page_title": vehicle.label,
        "page_eyebrow": translations["company_vehicle_detail"],
        "page_icon": "directions_car",
        "meta": [
            vehicle.get_ownership_display(),
            translations["company_active"] if vehicle.is_active else translations["company_inactive"],
        ],
        "sections": [
            {
                "eyebrow": translations["company_vehicle_data"],
                "title": translations["company_vehicle_detail"],
                "items": [
                    {"label": translations["company_field_label"], "value": vehicle.label},
                    {"label": translations["company_field_plate"], "value": vehicle.plate},
                    {"label": translations["company_field_ownership"], "value": vehicle.get_ownership_display()},
                    {"label": translations["company_created_at"], "value": localtime(vehicle.created_at).strftime("%d/%m/%Y %H:%M")},
                ],
            },
            {
                "eyebrow": translations["company_resources"],
                "title": translations["company_resource_state"],
                "items": [
                    {"label": translations["company_field_default_rate_per_km"], "value": f"{vehicle.default_rate_per_km:.4f} €/km" if vehicle.default_rate_per_km is not None else ""},
                    {"label": translations["company_field_is_active"], "value": translations["yes"] if vehicle.is_active else translations["no"]},
                ],
            },
        ],
        "notes": vehicle.notes,
        "edit_url_name": "tracker:company_edit_vehicle",
        "back_url_name": "tracker:company_vehicles",
        "delete_url_name": "tracker:company_delete_vehicle",
        "edit_label": translations["company_edit_vehicle"],
        "back_label": translations["company_vehicles_title"],
        "delete_label": translations["delete"],
        "delete_confirm": translations["company_delete_item_confirm"],
        "object_pk": vehicle.pk,
    })


@login_required
def company_edit_vehicle(request, pk):
    translations = request_translations(request)
    vehicle = get_company_resource_for_user(request, CompanyVehicle, pk, permission="can_manage_payroll")
    if vehicle is None:
        messages.info(request, translations["company_vehicle_not_available"])
        return redirect("tracker:company_vehicles")

    if request.method == "POST":
        form = CompanyVehicleForm(request.POST, instance=vehicle)
        if form.is_valid():
            form.save()
            messages.success(request, translations["company_vehicle_updated"])
            return redirect("tracker:company_vehicle_detail", pk=vehicle.pk)
    else:
        form = CompanyVehicleForm(instance=vehicle)
    localize_company_form(form, translations)

    return render(request, "company_form.html", {
        "form": form,
        "profile": vehicle.profile,
        "title": translations["company_edit_vehicle"],
        "subtitle": translations["company_vehicle_form_subtitle"],
        "icon": "directions_car",
        "submit_label": translations["save"],
        "back_url": reverse("tracker:company_vehicle_detail", args=[vehicle.pk]),
        "company_access": company_access_context(request.user, vehicle.profile),
    })


@login_required
@require_POST
def company_delete_vehicle(request, pk):
    translations = request_translations(request)
    vehicle = get_company_resource_for_user(request, CompanyVehicle, pk, permission="can_manage_payroll")
    if vehicle is None:
        messages.info(request, translations["company_vehicle_not_available"])
        return redirect("tracker:company_vehicles")

    add_company_delete_messages(
        request,
        translations,
        *delete_company_instances([vehicle]),
    )
    return redirect("tracker:company_vehicles")


@login_required
def company_mileage_calculator(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_payroll"):
        return company_permission_denied_response(request, translations)

    fiscal_settings = get_company_fiscal_settings(profile)
    calculation = None
    if request.method == "POST":
        form = CompanyMileageExpenseForm(request.POST, profile=profile, fiscal_settings=fiscal_settings)
        if form.is_valid():
            mileage = form.save(commit=False)
            mileage.profile = profile
            mileage.total_amount = as_money(mileage.kilometers * mileage.rate_per_km)
            mileage.save()
            calculation = mileage
            messages.success(request, translations["company_mileage_created"])
            return redirect("tracker:company_mileage_calculator")
    else:
        form = CompanyMileageExpenseForm(profile=profile, fiscal_settings=fiscal_settings)
    localize_company_form(form, translations)

    return render(request, "company_mileage_calculator.html", {
        "profile": profile,
        "form": form,
        "calculation": calculation,
        "employees_count": profile.employees.filter(is_active=True).count(),
        "vehicles_count": profile.vehicles.filter(is_active=True).count(),
        "mileage_context": build_mileage_context(profile, translations),
    })


@login_required
def company_payroll_calculator(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_payroll"):
        return company_permission_denied_response(request, translations)

    fiscal_settings = get_company_fiscal_settings(profile)
    result = None
    calculation = None
    if request.method == "POST":
        form = CompanyPayrollCalculatorForm(request.POST, profile=profile, fiscal_settings=fiscal_settings)
        if form.is_valid():
            result = build_payroll_calculation(form.cleaned_data)
            cleaned = form.cleaned_data
            due_date = cleaned.get("due_date") or company_month_bounds(
                cleaned["period_month"].year,
                cleaned["period_month"].month,
            )[1]
            with db_transaction.atomic():
                calculation = CompanyPayrollCalculation.objects.create(
                    profile=profile,
                    employee=cleaned.get("employee"),
                    payment_kind=cleaned["payment_kind"],
                    period_month=cleaned["period_month"],
                    gross_amount=as_money(cleaned["gross_amount"]),
                    taxable_allowances=as_money(cleaned.get("taxable_allowances") or ZERO),
                    non_taxable_allowances=as_money(cleaned.get("non_taxable_allowances") or ZERO),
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
                        request.user,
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

                    social_security_due = clamp_day(
                        add_months(cleaned["period_month"], 1).year,
                        add_months(cleaned["period_month"], 1).month,
                        20,
                    )
                    if result["social_security_total"] > ZERO:
                        ss_record = create_scheduled_company_record(
                            profile,
                            request.user,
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
                        calculation.social_security_record = ss_record

                    withholding_due = social_security_due
                    if result["withholding_amount"] > ZERO:
                        withholding_record = create_scheduled_company_record(
                            profile,
                            request.user,
                            record_type="tax",
                            description=f"{translations['company_withholding_tax']} - {person_label} - {period_label}"[:220],
                            issue_date=cleaned["period_month"],
                            due_date=withholding_due,
                            total_amount=result["withholding_amount"],
                            category=translations["company_withholding_tax"],
                            cost_center=translations["company_category_people"],
                            payment_method=translations["company_state_payment"],
                            bank_account=cleaned.get("bank_account"),
                            scheduled_for=withholding_due,
                            calculation_source="payroll_withholding",
                            calculation_source_id=calculation.id,
                        )
                        calculation.withholding_record = withholding_record

                    calculation.save(update_fields=[
                        "net_payment_record",
                        "social_security_record",
                        "withholding_record",
                    ])
                    messages.success(request, translations["company_payroll_scheduled_created"])
                    return redirect("tracker:company_scheduled_transactions")
                messages.success(request, translations["company_payroll_saved"])
    else:
        form = CompanyPayrollCalculatorForm(profile=profile, fiscal_settings=fiscal_settings)
    localize_company_form(form, translations)

    return render(request, "company_payroll_calculator.html", {
        "profile": profile,
        "form": form,
        "result": result,
        "calculation": calculation,
    })


@login_required
def company_scheduled_transactions(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()

    if request.method == "POST":
        if not require_company_permission(request, profile, "can_manage_records"):
            return company_permission_denied_response(request, translations)

        selected_ids = [
            int(raw_id)
            for raw_id in request.POST.getlist("record_ids")
            if str(raw_id).isdigit()
        ]
        fallback_bank_account = None
        fallback_bank_account_id = request.POST.get("fallback_bank_account")
        if fallback_bank_account_id:
            fallback_bank_account = profile.bank_accounts.filter(id=fallback_bank_account_id).first()

        executed_count = 0
        skipped_count = 0
        with db_transaction.atomic():
            records = (
                CompanyFinancialRecord.objects
                .select_for_update(of=("self",))
                .filter(profile=profile, id__in=selected_ids, is_scheduled=True)
                .exclude(payment_status__in=["paid", "cancelled"])
                .select_related("bank_account")
            )
            for record in records:
                try:
                    bank_account = record.bank_account or fallback_bank_account
                    execute_company_financial_record(record, bank_account=bank_account)
                    executed_count += 1
                except ValidationError:
                    skipped_count += 1

        if executed_count:
            messages.success(request, translations["company_scheduled_executed"].format(count=executed_count))
        if skipped_count:
            messages.error(request, translations["company_scheduled_skipped"].format(count=skipped_count))
        if not selected_ids:
            messages.info(request, translations["company_scheduled_select_one"])
        return redirect("tracker:company_scheduled_transactions")

    records = (
        profile.financial_records
        .filter(is_scheduled=True)
        .exclude(calculation_source="mileage")
        .exclude(payment_status__in=["paid", "cancelled"])
        .select_related("counterparty", "bank_account")
        .order_by("scheduled_for", "due_date", "issue_date", "created_at")
    )
    scheduled_obligations = list(
        profile.tax_obligations
        .filter(status__in=["pending", "preparing", "late"])
        .select_related("associated_document")
        .order_by("due_date")[:12]
    )
    scheduled_obligations_count = len(scheduled_obligations)
    paginator = Paginator(records, 20)
    page = paginator.get_page(request.GET.get("page", 1))
    projected_delta = sum((financial_record_bank_delta(record) for record in page.object_list), ZERO)

    return render(request, "company_scheduled_transactions.html", {
        "profile": profile,
        "records_page": page,
        "scheduled_obligations": scheduled_obligations,
        "scheduled_obligations_count": scheduled_obligations_count,
        "scheduled_total_count": page.paginator.count + scheduled_obligations_count,
        "bank_accounts": profile.bank_accounts.all(),
        "projected_delta": as_money(projected_delta),
    })


@login_required
def company_bank_reconciliation(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_records"):
        return company_permission_denied_response(request, translations)

    if request.method == "POST":
        action = request.POST.get("action") or "import"
        if action == "import":
            form = CompanyBankStatementImportForm(request.POST, request.FILES, profile=profile)
            if form.is_valid():
                bank_account = form.cleaned_data.get("bank_account")
                created_count = 0
                skipped_count = 0
                try:
                    parsed_rows = list(parse_bank_statement_file(form.cleaned_data["statement_file"]))
                except (OSError, UnicodeDecodeError, ValueError):
                    parsed_rows = None
                if parsed_rows is None:
                    messages.error(request, translations.get("company_bank_import_invalid", "Upload a valid CSV statement file."))
                else:
                    for row in parsed_rows:
                        fingerprint = bank_statement_fingerprint(profile, bank_account, row)
                        _line, created = CompanyBankStatementLine.objects.get_or_create(
                            profile=profile,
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
                    messages.success(
                        request,
                        translations.get("company_bank_import_done", "Imported {created} bank lines, skipped {skipped} duplicates.").format(
                            created=created_count,
                            skipped=skipped_count,
                        ),
                    )
            else:
                messages.error(request, translations.get("company_bank_import_invalid", "Upload a valid CSV statement file."))
            return redirect("tracker:company_bank_reconciliation")

        line_id = request.POST.get("line_id") or ""
        line = (
            profile.bank_statement_lines
            .filter(pk=line_id)
            .select_related("matched_record", "bank_account")
            .first()
            if str(line_id).isdigit()
            else None
        )
        if line is None:
            messages.info(request, translations.get("company_bank_line_not_available", "Bank line not available."))
            return redirect("tracker:company_bank_reconciliation")

        if action == "match":
            record_id = request.POST.get("record_id") or ""
            record = (
                profile.financial_records
                .filter(pk=record_id)
                .select_related("bank_account")
                .first()
                if str(record_id).isdigit()
                else None
            )
            if record and record.settlement_history:
                try:
                    match_bank_line_installment(profile, line.pk, record.pk, request.POST.get("settlement_index"))
                except ValidationError as error:
                    messages.error(request, "; ".join(error.messages))
                else:
                    messages.success(request, translations.get("company_bank_line_matched", "Bank line matched."))
                return redirect("tracker:company_bank_reconciliation")
            if request.POST.get("settlement_index") not in (None, ""):
                messages.error(request, "Este movimento não tem a parcela selecionada.")
                return redirect("tracker:company_bank_reconciliation")
            if record is None:
                messages.info(request, translations.get("company_record_not_available", "Record not available."))
            elif record.settlement_parent_id:
                messages.error(request, "Selecione esta parcela através do movimento original.")
            elif record.payer_employee_id:
                messages.error(request, "An employee-paid expense cannot be matched to a company bank payment.")
            elif record.calculation_source == "employee_reimbursement_correction":
                messages.error(request, "A bookkeeping correction is not a bank transaction.")
            elif record.calculation_source in {"employee_reimbursement", "employee_reimbursement_correction"} and line.bank_account_id and line.bank_account_id != record.bank_account_id:
                messages.error(request, "The bank line must belong to the reimbursement account.")
            elif record.calculation_source == "employee_reimbursement" and line.amount >= 0:
                messages.error(request, "The bank line direction does not match the reimbursement.")
            elif as_money(record.total_amount) != bank_line_abs_amount(line):
                messages.error(request, translations.get("company_bank_match_amount_mismatch", "The selected record amount does not match the bank line."))
            else:
                with db_transaction.atomic():
                    record = profile.financial_records.select_for_update().filter(pk=record.pk).first()
                    if record is None:
                        messages.error(request, "Record not available.")
                        return redirect("tracker:company_bank_reconciliation")
                    line = profile.bank_statement_lines.select_for_update().get(pk=line.pk)
                    if record.settlement_history:
                        messages.error(request, "O movimento foi alterado; selecione uma parcela.")
                        return redirect("tracker:company_bank_reconciliation")
                    if line.status != "unmatched" or record.bank_statement_lines.filter(status="matched").exists():
                        messages.error(request, "The bank line or movement is already matched.")
                        return redirect("tracker:company_bank_reconciliation")
                    if record.payment_status == "cancelled" or as_money(record.total_amount) != bank_line_abs_amount(line):
                        messages.error(request, "The movement is cancelled or its amount no longer matches.")
                        return redirect("tracker:company_bank_reconciliation")
                    if (line.amount > 0) != (record.record_type == "income") or (
                        line.amount < 0 and record.record_type not in {"expense", "payroll", "tax"}
                        and record.calculation_source != "employee_reimbursement"
                    ):
                        messages.error(request, "The bank line direction does not match the movement.")
                        return redirect("tracker:company_bank_reconciliation")
                    if record.bank_account_id and line.bank_account_id and record.bank_account_id != line.bank_account_id:
                        messages.error(request, "The bank line must belong to the movement account.")
                        return redirect("tracker:company_bank_reconciliation")
                    if record.payer_employee_id or record.calculation_source == "employee_reimbursement_correction":
                        messages.error(request, "This record cannot be matched to a bank line.")
                        return redirect("tracker:company_bank_reconciliation")
                    if record.balance_managed and record.bank_account_id and line.bank_account_id and record.bank_account_id != line.bank_account_id:
                        messages.error(request, "The bank line must belong to the expense account.")
                        return redirect("tracker:company_bank_reconciliation")
                    if record.balance_managed and record.bank_statement_lines.filter(status="matched").exclude(pk=line.pk).exists():
                        messages.error(request, "This expense is already matched to a bank line.")
                        return redirect("tracker:company_bank_reconciliation")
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
                        from api.views import sync_company_fiscal_obligations

                        sync_qr_withholding(record)
                        paid_on = record.payment_date or record.issue_date
                        sync_company_fiscal_obligations(profile, get_company_fiscal_settings(profile), paid_on.year, paid_on.month)
                    line.matched_record = record
                    line.status = "matched"
                    line.matched_at = record.bank_reconciled_at
                    line.save(update_fields=["matched_record", "status", "matched_at"])
                messages.success(request, translations.get("company_bank_line_matched", "Bank line matched."))
        elif action == "unmatch":
            with db_transaction.atomic():
                record_id = line.matched_record_id
                record = profile.financial_records.select_for_update().filter(pk=record_id).first() if record_id else None
                line = profile.bank_statement_lines.select_for_update().get(pk=line.pk)
                if line.status != "matched" or line.matched_record_id != record_id:
                    messages.error(request, "The bank line is not matched or has changed.")
                    return redirect("tracker:company_bank_reconciliation")
                line.matched_record = None
                was_installment = line.matched_settlement_index is not None
                line.matched_settlement_index = None
                line.status = "unmatched"
                line.matched_at = None
                line.save(update_fields=["matched_record", "matched_settlement_index", "status", "matched_at"])
                if record and (was_installment or not record.bank_statement_lines.filter(status="matched").exists()):
                    record.bank_reconciled_at = None
                    record.save(update_fields=["bank_reconciled_at"])
            messages.success(request, translations.get("company_bank_line_unmatched", "Bank line unmatched."))
        elif action == "ignore":
            with db_transaction.atomic():
                line = profile.bank_statement_lines.select_for_update().get(pk=line.pk)
                if line.status != "unmatched":
                    messages.error(request, "Only unmatched bank lines can be ignored.")
                    return redirect("tracker:company_bank_reconciliation")
                line.matched_record = None
                line.matched_settlement_index = None
                line.status = "ignored"
                line.matched_at = None
                line.save(update_fields=["matched_record", "matched_settlement_index", "status", "matched_at"])
            messages.success(request, translations.get("company_bank_line_ignored", "Bank line ignored."))
        return redirect("tracker:company_bank_reconciliation")

    import_form = CompanyBankStatementImportForm(profile=profile)
    unmatched_lines = (
        profile.bank_statement_lines
        .filter(status="unmatched")
        .select_related("bank_account")
        .order_by("-transaction_date", "-imported_at")[:20]
    )
    line_rows = [
        {
            "line": line,
            "absolute_amount": bank_line_abs_amount(line),
            "is_inflow": line.amount > ZERO,
            "candidates": bank_line_match_candidates(line),
        }
        for line in unmatched_lines
    ]
    matched_lines = (
        profile.bank_statement_lines
        .filter(status="matched")
        .select_related("bank_account", "matched_record")
        .order_by("-matched_at")[:12]
    )
    return render(request, "company_bank_reconciliation.html", {
        "profile": profile,
        "import_form": import_form,
        "line_rows": line_rows,
        "matched_lines": matched_lines,
        "unmatched_count": profile.bank_statement_lines.filter(status="unmatched").count(),
        "matched_count": profile.bank_statement_lines.filter(status="matched").count(),
        "ignored_count": profile.bank_statement_lines.filter(status="ignored").count(),
    })


@login_required
def company_activities(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()

    sync_company_activities(profile, request.user)
    if request.method == "POST":
        if not require_company_permission(request, profile, "can_manage_records"):
            return company_permission_denied_response(request, translations)

        activity = profile.activities.filter(pk=request.POST.get("activity_id")).first()
        action = request.POST.get("action")
        if activity is None:
            messages.info(request, translations.get("company_activity_not_available", "Activity not available."))
            return redirect("tracker:company_activities")
        if action == "done":
            activity.status = "done"
            activity.completed_at = now()
            activity.save(update_fields=["status", "completed_at"])
            messages.success(request, translations.get("company_activity_done", "Activity completed."))
        elif action == "cancel":
            activity.status = "cancelled"
            activity.save(update_fields=["status"])
            messages.success(request, translations.get("company_activity_cancelled", "Activity cancelled."))
        elif action == "snooze":
            activity.due_date = now().date() + timedelta(days=7)
            activity.save(update_fields=["due_date"])
            messages.success(request, translations.get("company_activity_snoozed", "Activity snoozed."))
        return redirect("tracker:company_activities")

    status = request.GET.get("status") or "open"
    activities = profile.activities.select_related("assigned_to")
    if status in choice_values(CompanyActivity.STATUS_CHOICES):
        activities = activities.filter(status=status)
    activity_rows = [
        {
            "activity": activity,
            "url": activity_target_url(activity),
        }
        for activity in activities.order_by("due_date", "-created_at")[:80]
    ]
    return render(request, "company_activities.html", {
        "profile": profile,
        "activity_rows": activity_rows,
        "selected_status": status,
        "status_choices": CompanyActivity.STATUS_CHOICES,
        "open_count": profile.activities.filter(status="open").count(),
        "late_count": profile.activities.filter(status="open", due_date__lt=now().date()).count(),
    })


@login_required
def company_seed_obligations(request):
    profile = get_user_company_profile(request)
    translations = request_translations(request)
    if profile is None:
        messages.info(request, translations["company_create_profile_first"])
        return redirect_to_company_setup()
    if not require_company_permission(request, profile, "can_manage_records"):
        return company_permission_denied_response(request, translations)
    if request.method != "POST":
        return redirect("tracker:company_dashboard")

    year = int(request.POST.get("year", now().year))
    month = int(request.POST.get("month", now().month))
    period_start, period_end = company_month_bounds(year, month)
    created_count = 0
    for item in build_default_company_obligations(profile, period_start):
        existing = CompanyTaxObligation.objects.filter(
            profile=profile,
            obligation_type=item["obligation_type"],
            period_start=period_start,
            period_end=period_end,
            due_date=item["due_date"],
        ).exists()
        if existing:
            continue
        CompanyTaxObligation.objects.create(
            profile=profile,
            obligation_type=item["obligation_type"],
            title=item["title"],
            period_start=period_start,
            period_end=period_end,
            due_date=item["due_date"],
            responsible=item["responsible"],
            notes=item["notes"],
        )
        created_count += 1

    if created_count:
        messages.success(request, translations["company_obligations_seeded"].format(count=created_count, month=f"{month:02d}", year=year))
    else:
        messages.info(request, translations["company_obligations_seed_exists"])
    return redirect(f"{reverse('tracker:company_dashboard')}?year={year}&month={month}#obligations")


def create_monthly_mileage_reimbursements(profile, created_by, year, month, translations):
    period_start, period_end = company_month_bounds(year, month)
    fiscal_settings = get_company_fiscal_settings(profile)
    with db_transaction.atomic():
        mileage_expenses = list(
            CompanyMileageExpense.objects
            .select_for_update()
            .filter(
                profile=profile,
                trip_date__range=[period_start, period_end],
                financial_record__isnull=True,
            )
            .select_related("employee", "vehicle")
            .order_by("employee__name", "trip_date", "created_at")
        )
        grouped_expenses = defaultdict(list)
        for mileage in mileage_expenses:
            grouped_expenses[mileage.employee].append(mileage)

        records = []
        for employee, expenses in grouped_expenses.items():
            total_amount = as_money(sum((item.total_amount for item in expenses), ZERO))
            description = translations.get(
                "company_mileage_reimbursement_description",
                "Mileage reimbursement {month}/{year} - {employee}",
            ).format(
                month=f"{month:02d}",
                year=year,
                employee=employee.name,
            )[:220]
            fiscal_breakdown = calculate_transaction_breakdown(
                record_type="expense",
                amount_without_vat=total_amount,
                vat_rate=ZERO,
                withholding_rate=ZERO,
                vat_treatment="not_subject",
                service_kind="operational",
                settings=fiscal_settings,
            )
            fiscal_breakdown["relatedCalculations"] = [
                calculate_autonomous_tax_breakdown(
                    base_amount=total_amount,
                    category="private_vehicle_kilometres",
                    settings=fiscal_settings,
                )
            ]
            notes = "\n".join(
                f"{item.trip_date:%d/%m/%Y}: {item.notes}"
                for item in expenses
                if item.notes
            )
            record = CompanyFinancialRecord.objects.create(
                profile=profile,
                created_by=created_by,
                record_type="expense",
                description=description,
                counterparty_tax_id=employee.nif,
                issue_date=period_end,
                due_date=period_end,
                amount_without_vat=total_amount,
                vat_amount=ZERO,
                total_amount=total_amount,
                category=translations["company_category_travel"],
                cost_center=employee.name[:180],
                service_kind="operational",
                vat_treatment="not_subject",
                payment_status="unpaid",
                calculation_source="mileage",
                fiscal_breakdown=fiscal_breakdown,
                notes=notes,
            )
            CompanyMileageExpense.objects.filter(
                pk__in=[item.pk for item in expenses],
                financial_record__isnull=True,
            ).update(financial_record=record)
            records.append(record)

    return records, as_money(sum((record.total_amount for record in records), ZERO))


def monthly_mileage_export_data(profile, year, month):
    period_start, period_end = company_month_bounds(year, month)
    mileage_expenses = list(
        profile.mileage_expenses
        .filter(trip_date__range=[period_start, period_end])
        .select_related("employee", "vehicle")
        .order_by("employee__name", "trip_date", "created_at")
    )
    grouped_expenses = defaultdict(list)
    for mileage in mileage_expenses:
        grouped_expenses[mileage.employee].append(mileage)
    if not grouped_expenses:
        grouped_expenses[None] = []

    month_names = (
        "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
        "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
    )
    template_path = os.path.join(
        os.path.dirname(__file__),
        "templates",
        "company_mileage_map_template.xlsx",
    )
    fiscal_settings = CompanyFiscalSettings.objects.filter(profile=profile).first()
    return grouped_expenses, month_names, template_path, fiscal_settings


def populate_monthly_mileage_map_sheet(
    worksheet,
    profile,
    year,
    month,
    employee,
    expenses,
    month_names,
    fiscal_settings,
):
    worksheet["A4"] = profile.display_name
    worksheet["B5"] = profile.headquarters or ""
    worksheet["C6"] = profile.nipc or ""
    worksheet["E6"] = month_names[month - 1]
    worksheet["F6"] = year
    worksheet["B45"] = employee.name if employee else ""
    worksheet["E45"] = employee.nif if employee else ""
    vehicle_labels = sorted({
        f"{item.vehicle.label} - {item.vehicle.plate}" if item.vehicle.plate
        else item.vehicle.label
        for item in expenses
        if item.vehicle
    })
    worksheet["E46"] = ", ".join(vehicle_labels)

    expenses_by_day = defaultdict(list)
    for mileage in expenses:
        expenses_by_day[mileage.trip_date.day].append(mileage)
    for day, day_expenses in expenses_by_day.items():
        row = day + 8
        worksheet.cell(row, 2).value = " | ".join(
            item.origin for item in day_expenses if item.origin
        )
        worksheet.cell(row, 3).value = " | ".join(
            item.destination for item in day_expenses if item.destination
        )
        worksheet.cell(row, 4).value = " | ".join(
            item.purpose for item in day_expenses if item.purpose
        )
        worksheet.cell(row, 6).value = sum(
            (item.kilometers for item in day_expenses), ZERO
        )

    total_kilometers = sum(
        (item.kilometers for item in expenses), ZERO
    )
    total_amount = sum((item.total_amount for item in expenses), ZERO)
    if total_kilometers:
        rate_per_km = (total_amount / total_kilometers).quantize(
            Decimal("0.0001"),
            rounding=ROUND_HALF_UP,
        )
    else:
        rate_per_km = (
            fiscal_settings.mileage_rate_per_km
            if fiscal_settings
            else Decimal("0.4000")
        )
    worksheet["D42"] = rate_per_km


def build_monthly_mileage_maps(profile, year, month):
    grouped_expenses, month_names, template_path, fiscal_settings = monthly_mileage_export_data(
        profile,
        year,
        month,
    )
    maps = []
    for employee, expenses in grouped_expenses.items():
        workbook = load_workbook(template_path)
        worksheet = workbook["KMS"]
        populate_monthly_mileage_map_sheet(
            worksheet,
            profile,
            year,
            month,
            employee,
            expenses,
            month_names,
            fiscal_settings,
        )

        workbook.calculation.fullCalcOnLoad = True
        workbook.calculation.forceFullCalc = True
        output = BytesIO()
        workbook.save(output)
        if employee:
            filename = (
                f"mapa_kms_{year}_{month:02d}_"
                f"{slugify(employee.name)}_{employee.pk}.xlsx"
            )
        else:
            filename = f"mapa_kms_{year}_{month:02d}_modelo.xlsx"
        maps.append((filename, output.getvalue()))
    return maps


def build_monthly_mileage_workbook(profile, year, month, employee):
    grouped_expenses, month_names, template_path, fiscal_settings = monthly_mileage_export_data(
        profile,
        year,
        month,
    )
    expenses = grouped_expenses.get(employee, [])
    workbook = load_workbook(template_path)
    worksheet = workbook["KMS"]
    populate_monthly_mileage_map_sheet(
        worksheet,
        profile,
        year,
        month,
        employee,
        expenses,
        month_names,
        fiscal_settings,
    )
    workbook.calculation.fullCalcOnLoad = True
    workbook.calculation.forceFullCalc = True
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


@login_required
def company_export_mileage_excel(request, year, month):
    profile = get_user_company_profile(request, permission="can_view_reports")
    if profile is None:
        raise Http404
    if year < 2000 or year > 2100 or month < 1 or month > 12:
        return HttpResponseBadRequest("A valid year and month are required.")

    employee_id = request.GET.get("employee_id")
    if not employee_id or not employee_id.isdigit():
        return HttpResponseBadRequest("A valid employee is required.")
    employee = get_object_or_404(profile.employees, pk=employee_id)
    workbook = build_monthly_mileage_workbook(profile, year, month, employee)
    response = HttpResponse(
        workbook,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="mapa_kms_{year}_{month:02d}_{slugify(employee.name)}_{employee.pk}.xlsx"'
    )
    return response


@login_required
def company_export_monthly(request, year, month):
    profile = get_user_company_profile(request, permission="can_view_reports")
    if profile is None:
        raise Http404
    translations = request_translations(request)
    period_start, period_end = company_month_bounds(year, month)
    records = list(
        profile.financial_records
        .filter(issue_date__range=[period_start, period_end], settlement_parent__isnull=True)
        .select_related("counterparty", "bank_account", "document", "payer_employee")
        .order_by("issue_date")
    )
    documents = list(
        profile.documents
        .filter(Q(issue_date__range=[period_start, period_end]) | Q(period_month__range=[period_start, period_end]))
        .select_related("counterparty")
        .order_by("issue_date", "created_at")
    )
    obligations = list(
        profile.tax_obligations
        .filter(Q(due_date__range=[period_start, period_end]) | Q(period_start=period_start))
        .select_related("associated_document")
        .order_by("due_date")
    )

    workbook = Workbook()
    summary = workbook.active
    summary.title = translations["company_export_summary_sheet"]
    summary.append([translations["company"], profile.display_name])
    summary.append([translations["period"], f"{period_start:%d/%m/%Y} - {period_end:%d/%m/%Y}"])
    summary.append([translations["company_export_income"], sum((row.total_amount for row in records if row.record_type == "income"), ZERO)])
    summary.append([translations["company_export_outflows"], sum((row.total_amount for row in records if row.record_type in {"expense", "payroll", "tax"}), ZERO)])
    summary.append([translations["company_documents"], len(documents)])
    summary.append([translations["company_tabs_obligations"], len(obligations)])

    records_sheet = workbook.create_sheet(translations["company_tabs_records"])
    records_sheet.append([
        translations["company_export_date"],
        translations["company_export_type"],
        translations["company_export_description"],
        translations["company_entities"],
        translations["company_field_category"],
        translations["company_export_base"],
        translations["company_export_vat"],
        translations["withholding"],
        translations["company_field_total_amount"],
        translations["company_field_payment_status"],
        translations["company_field_accounting_status"],
        translations["company_document"],
        translations["company_field_notes"],
        translations.get("company_export_record_id", "Record ID"),
        translations.get("company_field_payer_employee", "Paid personally by employee"),
        translations["company_field_bank_account"],
        translations["company_field_payment_method"],
        translations.get("company_export_source_record", "Source expense ID"),
    ])
    for row in records:
        records_sheet.append([
            row.issue_date.strftime("%d/%m/%Y") if row.issue_date else "",
            row.get_record_type_display(),
            row.description,
            row.counterparty.name if row.counterparty else "",
            row.category,
            row.amount_without_vat,
            row.vat_amount,
            row.withholding_amount,
            row.total_amount,
            row.get_payment_status_display(),
            row.get_accounting_status_display(),
            row.document.title if row.document else "",
            row.notes,
            row.pk,
            row.payer_employee.name if row.payer_employee else "",
            row.bank_account.label if row.bank_account else "",
            row.payment_method,
            row.calculation_source_id if row.calculation_source in {"employee_reimbursement", "employee_reimbursement_correction"} else "",
        ])

    docs_sheet = workbook.create_sheet(translations["company_documents"])
    docs_sheet.append([
        translations["company_export_date"],
        translations["company_export_type"],
        translations["company_field_title"],
        translations["company_entities"],
        translations["company_export_number"],
        translations["company_field_extracted_total"],
        translations["company_export_validation"],
        translations["company_field_accounting_status"],
        translations["company_field_file"],
    ])
    for doc in documents:
        docs_sheet.append([
            doc.issue_date.strftime("%d/%m/%Y") if doc.issue_date else "",
            doc.get_document_type_display(),
            doc.title,
            doc.counterparty.name if doc.counterparty else "",
            doc.invoice_number,
            doc.extracted_total,
            doc.get_status_display(),
            doc.get_accounting_status_display(),
            os.path.basename(doc.file.name) if doc.file else "",
        ])

    obligations_sheet = workbook.create_sheet(translations["company_tabs_obligations"])
    obligations_sheet.append([
        translations["company_export_due_date"],
        translations["company_export_type"],
        translations["company_field_title"],
        translations["company_field_responsible"],
        translations["company_field_status"],
        translations["company_field_estimated_amount"],
        translations["company_field_final_amount"],
        translations["company_document"],
        translations["company_field_notes"],
    ])
    for obligation in obligations:
        obligations_sheet.append([
            obligation.due_date.strftime("%d/%m/%Y"),
            obligation.get_obligation_type_display(),
            obligation.title,
            obligation.get_responsible_display(),
            obligation.get_status_display(),
            obligation.estimated_amount,
            obligation.final_amount,
            obligation.associated_document.title if obligation.associated_document else "",
            obligation.notes,
        ])

    for sheet in workbook.worksheets:
        for col in range(1, sheet.max_column + 1):
            letter = get_column_letter(col)
            sheet.column_dimensions[letter].width = min(42, max(12, max(
                len(str(cell.value or "")) for cell in sheet[letter]
            ) + 2))

    workbook_stream = BytesIO()
    workbook.save(workbook_stream)
    workbook_stream.seek(0)
    mileage_maps = build_monthly_mileage_maps(profile, year, month)

    zip_stream = BytesIO()
    with zipfile.ZipFile(zip_stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"resumo_empresa_{year}_{month:02d}.xlsx", workbook_stream.read())
        for filename, mileage_map in mileage_maps:
            archive.writestr(f"mapas_km/{filename}", mileage_map)
        for doc in documents:
            if not doc.file:
                continue
            try:
                doc.file.open("rb")
                archive.writestr(
                    f"documentos/{doc.id}_{os.path.basename(doc.file.name)}",
                    doc.file.read(),
                )
            finally:
                try:
                    doc.file.close()
                except Exception:
                    pass
    zip_stream.seek(0)

    response = HttpResponse(zip_stream.read(), content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="contabilista_{year}_{month:02d}.zip"'
    return response

@login_required
def dashboard(request):
    today = now()

    # Default start and end dates
    default_start_date = today.replace(day=1)
    default_end_date = today

    # Parse start and end dates from GET params
    def parse_date(date_str, default_date):
        try:
            return datetime.strptime(date_str, '%Y-%m-%d')
        except (ValueError, TypeError):
            return default_date

    start_date_str = request.GET.get('start', default_start_date.strftime('%Y-%m-%d'))
    end_date_str = request.GET.get('end', default_end_date.strftime('%Y-%m-%d'))

    start_date = parse_date(start_date_str, default_start_date)
    end_date = parse_date(end_date_str, default_end_date) + timedelta(days=1) - timedelta(seconds=1)

    # Fetch transactions and contributions with optimized queries
    transactions_pure = Transaction.objects.filter(
        user=request.user, 
        team__isnull=True, 
        date__range=[start_date, end_date]
    )

    contributions = Contribution.objects.filter(
        user=request.user, 
        excluded=False, 
        transaction__date__range=[start_date, end_date]
    ).select_related('transaction')

    # Update session only if needed
    if request.session.get('start_date') != start_date_str:
        request.session['start_date'] = start_date_str

    if request.session.get('end_date') != end_date_str:
        request.session['end_date'] = end_date_str

    # Prepare subscription warnings with optimized list comprehension
    subscriptions = Subscription.objects.filter(user=request.user, is_active=True).select_related('user')
    subs_renewal_warning = [
        subscription for subscription in subscriptions 
        if (next_due_date := subscription.get_next_transaction_date()) and 
        make_aware(datetime.combine(next_due_date, datetime.min.time())) <= today
    ]

    # Calculate balance and merge transactions
    current_balance = calculate_balance(transactions_pure, contributions)
    transactions = merge_and_sort_transactions(transactions_pure, contributions)

    # Add pagination to transactions
    page = request.GET.get('page', 1)  # Get the current page number from the request
    paginator = Paginator(transactions, 10)  # 10 transactions per page

    try:
        transactions_page = paginator.page(page)
    except PageNotAnInteger:
        transactions_page = paginator.page(1)  # Deliver the first page if page is not an integer
    except EmptyPage:
        transactions_page = paginator.page(paginator.num_pages)  # Deliver the last page if page is out of range

    unread_team_alerts = []
    if model_table_exists(TeamExpenseAlert):
        try:
            unread_team_alerts = (
                TeamExpenseAlert.objects
                .filter(recipient=request.user, is_read=False)
                .select_related('team', 'actor', 'transaction')
                .order_by('-created_at')[:6]
            )
        except (ProgrammingError, OperationalError):
            unread_team_alerts = []

    # Render the template
    return render(request, 'dashboard.html', {
        'current_balance': current_balance,
        'transactions': transactions_page,
        'start_date': start_date_str,
        'end_date': end_date_str,
        'subs_renewal_warning': subs_renewal_warning,
        'unread_team_alerts': unread_team_alerts,
    })


# Helper Function 1: Calculate Balance
def calculate_balance(transactions_pure, contributions):
    transaction_total = signed_total(
        totals_by_type(transactions_pure, 'transaction_type'),
        'transaction_type',
        'total',
    )
    contribution_total = signed_total(
        totals_by_type(contributions, 'transaction__transaction_type'),
        'transaction__transaction_type',
        'total',
    )
    return transaction_total + contribution_total


# Helper Function 2: Merge and Sort Transactions
def merge_and_sort_transactions(transactions_pure, contributions):
    combined_transactions = list(transactions_pure) + list(contributions)
    return sorted(
        combined_transactions,
        key=lambda x: x.date if isinstance(x, Transaction) else x.transaction.date,
        reverse=True
    )

@login_required
def get_balance_data(request):
    today = now()
    thirty_days_ago = today - timedelta(days=30)

    transactions_by_day = (
        Transaction.objects
        .filter(user=request.user, team__isnull=True, date__gte=thirty_days_ago)
        .annotate(day=TruncDate('date'))
        .values('day', 'transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )
    contributions_by_day = (
        Contribution.objects
        .filter(user=request.user, transaction__date__gte=thirty_days_ago, excluded=False)
        .annotate(day=TruncDate('transaction__date'))
        .values('day', 'transaction__transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )

    daily_totals = defaultdict(lambda: ZERO)
    for row in transactions_by_day:
        daily_totals[row['day']] += row['total'] if row['transaction_type'] == 'add' else -row['total']
    for row in contributions_by_day:
        daily_totals[row['day']] += row['total'] if row['transaction__transaction_type'] == 'add' else -row['total']

    current_balance = ZERO
    balance_data = []

    for i in range(31):
        day = thirty_days_ago + timedelta(days=i)
        day_key = day.date()
        current_balance += daily_totals[day_key]

        balance_data.append({
            'date': day.strftime('%Y-%m-%d'),
            'balance': current_balance
        })

    return JsonResponse(balance_data, safe=False)




@login_required
def add_transaction(request):
    user_language = getattr(request.user, 'language', 'en')  # Default to 'en' if language attribute is missing
    category_choices = Transaction.load_choices('category.json', language=user_language)  # Assuming you're loading categories from a JSON
    teams = Team.objects.filter(users=request.user)
    preselected_team_id = request.GET.get('team', '')
    
    if request.method == 'POST':
        preselected_team_id = request.POST.get('team', '')
        form = TransactionForm(request.POST, user=request.user)
        if form.is_valid():

            with db_transaction.atomic():  # Ensure atomicity
                # Create the transaction object but don't save it yet
                transaction = form.save(commit=False)
                transaction.user = request.user  # Assign current user as creator
                transaction.save()  # Save transaction first
                transaction_hash = transaction.transaction_hash

                if transaction.team:
                    return redirect('tracker:add_contribution', transaction_hash=transaction_hash)  # Replace with your URL name for success page
                else:
                    # Update goals with the same category
                    goals_with_same_category = list(Goals.objects.filter(user=request.user, category=transaction.category))
                    for goal in goals_with_same_category:
                        goal.current_amount += transaction.amount
                        if goal.current_amount >= goal.target_amount:
                            goal.is_completed = True
                    Goals.objects.bulk_update(goals_with_same_category, ['current_amount', 'is_completed'])

            return redirect('tracker:dashboard')

    else:
        form = TransactionForm(user=request.user)

    valid_team_ids = {str(team.id) for team in teams}
    if preselected_team_id not in valid_team_ids:
        preselected_team_id = ''

    return render(request, 'add_transaction.html', {
        'form': form,
        'teams': teams,
        'category_choices': category_choices,
        'preselected_team_id': preselected_team_id,
    })

@login_required
def add_contribution(request, transaction_hash):
    transaction = get_object_or_404(
        Transaction.objects.select_related('team', 'user'),
        transaction_hash=transaction_hash,
        user=request.user,
    )
    members = list(transaction.team.users.all().order_by('username'))
    members_count = len(members)
    if members_count == 0:
        return HttpResponseBadRequest("This team has no members to split with.")

    amount_per_member = as_money(transaction.amount / members_count)
    submitted_amounts = {}
    submitted_percentages = {}
    submitted_shares = {}
    split_mode = normalize_split_mode(request.POST.get('split_mode', 'equal'))
    include_payer_in_split = True
    if request.method == 'POST':
        include_payer_in_split = request.POST.get('include_payer_in_split') == 'on'
    existing_payer = (
        Contribution.objects
        .filter(transaction=transaction, excluded=False, paid=True)
        .order_by('id')
        .first()
    )
    selected_payer_id = str((existing_payer.user_id if existing_payer else transaction.user_id) or request.user.id)
    form = ContributionForm()

    if request.method == 'POST':
        split_mode = normalize_split_mode(request.POST.get('split_mode', split_mode))
        selected_payer_id = str(request.POST.get('payer_id') or selected_payer_id)
        include_payer_in_split = request.POST.get('include_payer_in_split') == 'on'
        payer = next((member for member in members if str(member.id) == selected_payer_id), None)
        if payer is None:
            messages.error(request, "Please choose a valid payer from the team.")
        else:
            try:
                amounts_by_user_id = {}
                expected_total = as_money(transaction.amount)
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
                        raw_amount = request.POST.get(f'amount_{member.id}')
                        submitted_amounts[member.id] = raw_amount
                        parsed_amount = parse_decimal_input(raw_amount)
                        if member.id == payer.id and not include_payer_in_split:
                            parsed_amount = ZERO
                            submitted_amounts[member.id] = str(ZERO)
                        if parsed_amount is None or parsed_amount < ZERO:
                            has_invalid_amount = True
                            continue
                        amounts_by_user_id[member.id] = parsed_amount
                    if has_invalid_amount or len(amounts_by_user_id) != members_count:
                        validation_error = "Every member must have a valid non-negative amount."
                elif split_mode == "equal":
                    weighted_members = [(member.id, Decimal("1")) for member in active_members]
                    allocated = allocate_weighted_amount(expected_total, weighted_members)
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
                        raw_percentage = request.POST.get(f'percentage_{member.id}')
                        submitted_percentages[member.id] = raw_percentage
                        if member.id == payer.id and not include_payer_in_split:
                            percentages_by_user_id[member.id] = ZERO
                            submitted_percentages[member.id] = str(ZERO)
                            continue

                        parsed_percentage = parse_non_negative_number(raw_percentage)
                        if parsed_percentage is None:
                            has_invalid_percentage = True
                            continue
                        percentages_by_user_id[member.id] = parsed_percentage
                        if member in active_members:
                            total_percentage += parsed_percentage

                    if has_invalid_percentage:
                        validation_error = "Every member must have a valid percentage."
                    elif as_money(total_percentage) != HUNDRED:
                        validation_error = "Percentages for included members must add up to 100."
                    else:
                        weighted_members = [
                            (member.id, percentages_by_user_id.get(member.id, ZERO))
                            for member in active_members
                        ]
                        allocated = allocate_weighted_amount(expected_total, weighted_members)
                        if allocated is None:
                            validation_error = "At least one included member must have a percentage above 0."
                        else:
                            for member in members:
                                amounts_by_user_id[member.id] = allocated.get(member.id, ZERO)
                elif split_mode == "shares":
                    shares_by_user_id = {}
                    has_invalid_share = False
                    for member in members:
                        raw_share = request.POST.get(f'share_{member.id}')
                        submitted_shares[member.id] = raw_share
                        if member.id == payer.id and not include_payer_in_split:
                            shares_by_user_id[member.id] = ZERO
                            submitted_shares[member.id] = str(ZERO)
                            continue

                        parsed_share = parse_non_negative_number(raw_share)
                        if parsed_share is None:
                            has_invalid_share = True
                            continue
                        shares_by_user_id[member.id] = parsed_share

                    if has_invalid_share:
                        validation_error = "Every member must have a valid share value."
                    else:
                        weighted_members = [
                            (member.id, shares_by_user_id.get(member.id, ZERO))
                            for member in active_members
                        ]
                        allocated = allocate_weighted_amount(expected_total, weighted_members)
                        if allocated is None:
                            validation_error = "At least one included member must have a share above 0."
                        else:
                            for member in members:
                                amounts_by_user_id[member.id] = allocated.get(member.id, ZERO)
                else:
                    validation_error = "Invalid split mode selected."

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

                if split_mode != "exact":
                    submitted_amounts = {
                        member.id: str(amounts_by_user_id.get(member.id, ZERO))
                        for member in members
                    }

                posted_total = as_money(sum(amounts_by_user_id.values(), ZERO))
                if validation_error:
                    messages.error(request, validation_error)
                elif len(contribution_rows) != members_count:
                    messages.error(request, "Every member must have a contribution amount.")
                elif not include_payer_in_split and amounts_by_user_id.get(payer.id, ZERO) != ZERO:
                    messages.error(request, "Payer share must be 0 when payer is excluded from split.")
                elif posted_total != expected_total:
                    messages.error(
                        request,
                        f"Split total ({posted_total}) must match transaction amount ({expected_total}).",
                    )
                else:
                    # Wrap the operation in a transaction to ensure atomicity
                    with db_transaction.atomic():
                        Contribution.objects.filter(
                            transaction=transaction,
                            user_id__in=amounts_by_user_id.keys(),
                            excluded=False,
                        ).delete()
                        Contribution.objects.bulk_create(contribution_rows)
                        # Keep a single paid flag anchored to the selected payer.
                        Contribution.objects.filter(transaction=transaction).exclude(user=payer).update(paid=False)

                        goals = list(Goals.objects.filter(
                            user_id__in=amounts_by_user_id.keys(),
                            category=transaction.category,
                        ))
                        for goal in goals:
                            goal.current_amount += amounts_by_user_id.get(goal.user_id, ZERO)
                            if goal.current_amount >= goal.target_amount:
                                goal.is_completed = True
                        Goals.objects.bulk_update(goals, ['current_amount', 'is_completed'])

                        # Notify all other team members that a shared expense was added.
                        notification_rows = []
                        for member in members:
                            if member.id == request.user.id:
                                continue
                            alert_message = (
                                f"{request.user.username} added {transaction.description} ({expected_total}), paid by {payer.username}"
                            )[:255]
                            notification_rows.append(
                                TeamExpenseAlert(
                                    team=transaction.team,
                                    transaction=transaction,
                                    recipient=member,
                                    actor=request.user,
                                    message=alert_message,
                                )
                            )
                        if notification_rows and model_table_exists(TeamExpenseAlert):
                            try:
                                TeamExpenseAlert.objects.bulk_create(notification_rows)
                            except (ProgrammingError, OperationalError):
                                pass

                    messages.success(request, "Shared expense created and team notified.")
                    return redirect('tracker:team_details', team_code=transaction.team.team_code)

            except Exception:
                # Log the error and show an error message
                logger.exception("Error processing contributions")
                messages.error(request, "There was an error processing the contributions.")

    else:
        # Keep default form for GET requests
        pass

    # Render the template with the form and context data
    return render(request, 'add_contribution.html', {
        'form': form,
        'members': members,
        'amount_per_member': amount_per_member,
        'transaction': transaction,
        'split_mode': split_mode,
        'include_payer_in_split': include_payer_in_split,
        'submitted_amounts': {str(user_id): amount for user_id, amount in submitted_amounts.items()},
        'submitted_percentages': {str(user_id): value for user_id, value in submitted_percentages.items()},
        'submitted_shares': {str(user_id): value for user_id, value in submitted_shares.items()},
        'selected_payer_id': selected_payer_id,
    })


@login_required
def get_team_members(request, pk):
    try:
        team = Team.objects.filter(users=request.user).get(pk=pk)
        members = team.users.all()  # Assuming a ManyToMany relationship named 'users'
        members_data = [{"id": member.id, "username": member.username} for member in members]
        
        return JsonResponse({"members": members_data}, status=200)
    except Team.DoesNotExist:
        return JsonResponse({"error": "Team not found."}, status=404)

@login_required
def edit_transaction(request, transaction_hash):
    # Get the transaction object or return a 404 if not found
    transaction = get_object_or_404(Transaction, transaction_hash=transaction_hash, user=request.user)

    # If the form is submitted
    if request.method == "POST":
        form = TransactionForm(request.POST, instance=transaction, user=request.user)
        if form.is_valid():
            transaction = form.save(commit=False)
            transaction.save()
            if transaction.team:
                return redirect('tracker:add_contribution', transaction_hash=transaction_hash)  # Redirect to the dashboard or another page
            else:
                return redirect('tracker:dashboard')
    else:
        # Pre-fill the form with the transaction's current data
        form = TransactionForm(instance=transaction, user=request.user)

    teams = Team.objects.filter(users=request.user)  # Fetch teams the user is part of
    category_choices = Transaction.load_choices('category.json', language=request.user.language)  # Assuming you have category choices in the model

    return render(request, "edit_transaction.html", {
        "form": form,
        "transaction": transaction,
        "teams": teams,
        "category_choices": category_choices,
    })


@login_required
def delete_transaction(request, transaction_hash):
    # Fetch the transaction by transaction_hash
    transaction = get_object_or_404(Transaction, transaction_hash=transaction_hash, user=request.user)

    if request.method == 'POST':
        try:
            transaction.delete()
        except (ProgrammingError, OperationalError):
            # Compatibility path for partially migrated environments where some
            # related tables (like TeamExpenseAlert) may not exist yet.
            with db_transaction.atomic():
                contribution_qs = Contribution.objects.filter(transaction_id=transaction.id)
                contribution_qs._raw_delete(using=contribution_qs.db)

                if model_table_exists(TeamExpenseAlert):
                    alert_qs = TeamExpenseAlert.objects.filter(transaction_id=transaction.id)
                    alert_qs._raw_delete(using=alert_qs.db)

                transaction_qs = Transaction.objects.filter(pk=transaction.pk)
                transaction_qs._raw_delete(using=transaction_qs.db)
        messages.success(request, "Transaction deleted successfully!")
        return redirect('tracker:dashboard')  # Redirect to dashboard after delete

    return render(request, 'delete_transaction.html', {'transaction': transaction})

@login_required
def exclude_contribution(request, pk):
    contribution = get_object_or_404(Contribution, pk=pk, user=request.user)
    
    if request.method == 'POST':
        # Exclude the contribution and redirect to the dashboard
        contribution.exclude()
        return redirect('tracker:dashboard')
    
    # Render a confirmation page for GET requests
    return render(request, 'exclude_contribution.html', {'contribution': contribution})

@login_required
def goals_progress(request):
    goals = list(Goals.objects.filter(user=request.user))
    for goal in goals:
        raw_progress = float(goal.get_progress() or 0)
        goal.progress_percent = min(max(raw_progress, 0), 100)
        goal.progress_value = round(raw_progress, 1)
        remaining = (goal.target_amount or ZERO) - (goal.current_amount or ZERO)
        goal.remaining_amount = as_money(remaining if remaining > ZERO else ZERO)

    total_goals = len(goals)
    completed_goals = sum(1 for goal in goals if goal.is_completed)
    active_goals = total_goals - completed_goals
    average_progress = round(
        sum(goal.progress_percent for goal in goals) / total_goals,
        1,
    ) if total_goals else 0
    total_target_amount = as_money(sum((goal.target_amount or ZERO for goal in goals), ZERO))
    total_current_amount = as_money(sum((goal.current_amount or ZERO for goal in goals), ZERO))

    return render(request, 'list_goals.html', context={
        'goals': goals,
        'total_goals': total_goals,
        'completed_goals': completed_goals,
        'active_goals': active_goals,
        'average_progress': average_progress,
        'total_target_amount': total_target_amount,
        'total_current_amount': total_current_amount,
    })

@login_required
def create_goal(request):
    if request.method == "POST":
        form = GoalForm(request.POST, user=request.user)
        if form.is_valid():
            goal = form.save(commit=False)
            goal.user = request.user  # Assign the current logged-in user to the goal
            try:
                goal.save()  # This will trigger the validation in the model's save method
                messages.success(request, 'Goal created successfully!')
                return redirect('tracker:goals_progress')  # Redirect to a goal list or another appropriate page
            except ValidationError as e:
                # If a ValidationError is raised, add it to the form's errors
                form.add_error(None, e.message)
                messages.error(request, e.message)  # Pass the error message to the user
        else:
            messages.error(request, 'There was an error with your form submission. Please try again.')
    else:
        form = GoalForm(user=request.user)

    category_choices = Goals.load_choices('category.json', language=request.user.language) 
    return render(request, 'add_goal.html', {'form': form, "category_choices": category_choices})

@login_required
def edit_goal(request, pk):
    goal = get_object_or_404(Goals, id=pk, user=request.user)
    
    if request.method == "POST":
        form = GoalForm(request.POST, instance=goal, user=request.user)
        if form.is_valid():
            try:
                form.save()
                messages.success(request, 'Goal updated successfully!')
                return redirect('tracker:goals_progress')  # Redirect to a list or detail page
            except ValidationError as e:
                # If a ValidationError is raised, add it to the form's errors
                form.add_error(None, e.message)
                messages.error(request, e.message)  # Pass the error message to the user
        else:
            messages.error(request, 'There was an error with your form submission. Please try again.')
    else:
        form = GoalForm(instance=goal, user=request.user)

    category_choices = Goals.load_choices('category.json', language=request.user.language) 
    return render(request, 'edit_goal.html', {'form': form, 'goal': goal, "category_choices": category_choices})

@login_required
def delete_goal(request, pk):
    goal = get_object_or_404(Goals, id=pk, user=request.user)

    if request.method == 'POST':
        goal.delete()
        messages.success(request, 'Goal deleted successfully.')
        return redirect('tracker:goals_progress')  # Redirect to the goal list after deletion

    return render(request, 'delete_goal.html', {'goal': goal})


@login_required
def investments(request):
    investment_rows = list(PersonalInvestment.objects.filter(user=request.user))
    total_initial = ZERO
    total_current = ZERO
    total_projected = ZERO
    total_net_interest = ZERO
    for investment in investment_rows:
        investment.projection = investment_projection(investment)
        investment.type_label = investment.get_investment_type_display()
        investment.status_label = investment.get_status_display()
        total_initial += investment.initial_amount or ZERO
        total_current += investment.current_value or ZERO
        total_projected += Decimal(investment.projection["projectedValue"])
        total_net_interest += Decimal(investment.projection["netInterest"])

    return render(request, 'list_investments.html', {
        'investments': investment_rows,
        'total_initial': as_money(total_initial),
        'total_current': as_money(total_current),
        'total_gain': as_money(total_current - total_initial),
        'total_projected': as_money(total_projected),
        'total_net_interest': as_money(total_net_interest),
    })


@login_required
def add_investment(request):
    if request.method == 'POST':
        form = PersonalInvestmentForm(request.POST)
        if form.is_valid():
            investment = form.save(commit=False)
            investment.user = request.user
            investment.save()
            messages.success(request, 'Investment created successfully.')
            return redirect('tracker:investments')
        messages.error(request, 'Please correct the investment details.')
    else:
        form = PersonalInvestmentForm(initial={
            'start_date': date.today(),
            'status': 'active',
            'interest_compounds': True,
            'compounding_frequency': 'annually',
        })
    return render(request, 'investment_form.html', {
        'form': form,
        'page_title': 'Add investment',
        'submit_label': 'Save investment',
    })


@login_required
def edit_investment(request, pk):
    investment = get_object_or_404(PersonalInvestment, pk=pk, user=request.user)
    if request.method == 'POST':
        form = PersonalInvestmentForm(request.POST, instance=investment)
        if form.is_valid():
            form.save()
            messages.success(request, 'Investment updated successfully.')
            return redirect('tracker:investments')
        messages.error(request, 'Please correct the investment details.')
    else:
        form = PersonalInvestmentForm(instance=investment)
    return render(request, 'investment_form.html', {
        'form': form,
        'investment': investment,
        'page_title': 'Edit investment',
        'submit_label': 'Save changes',
    })


@login_required
def delete_investment(request, pk):
    investment = get_object_or_404(PersonalInvestment, pk=pk, user=request.user)
    if request.method == 'POST':
        investment.delete()
        messages.success(request, 'Investment deleted successfully.')
        return redirect('tracker:investments')
    return render(request, 'delete_investment.html', {'investment': investment})

@login_required
def get_graph_data(request):
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    

    # Parse the start and end date if provided
    if start_date and end_date:
        start_date = datetime.strptime(start_date, '%Y-%m-%d')
        end_date = datetime.strptime(end_date, '%Y-%m-%d')
        
    else:
        # Default to the last 7 days if no date range is provided
        end_date = now()
        start_date = end_date - timedelta(days=7)

    # Get the selected team IDs from the request
    try:
        selected_team_ids = [int(team_id) for team_id in request.GET.getlist('team_ids')]
    except ValueError:
        return JsonResponse({"error": "Invalid team id."}, status=400)

    teams = list(Team.objects.filter(users=request.user, id__in=selected_team_ids).only('id', 'name'))
    team_totals = {team.id: ZERO for team in teams}

    transaction_rows = (
        Transaction.objects
        .filter(
            user=request.user,
            team__id__in=team_totals.keys(),
            date__range=[start_date, end_date]
        )
        .values('team_id', 'transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )
    contribution_rows = (
        Contribution.objects
        .filter(
            user=request.user,
            excluded=False,
            transaction__date__range=[start_date, end_date],
            transaction__team__id__in=team_totals.keys()
        )
        .values('transaction__team_id', 'transaction__transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )

    for row in transaction_rows:
        team_totals[row['team_id']] += row['total'] if row['transaction_type'] == 'add' else -row['total']
    for row in contribution_rows:
        team_id = row['transaction__team_id']
        team_totals[team_id] += row['total'] if row['transaction__transaction_type'] == 'add' else -row['total']

    total_spent_per_team = [
        {
            'team': team.name,
            'total_spent': team_totals[team.id]
        }
        for team in teams
    ]



    return JsonResponse({
        'total_spent_per_team': total_spent_per_team
    })

@login_required
def create_subscriptions(request):
    category_choices = Subscription.load_choices('category.json', request.user.language)    
    if request.method == 'POST':
        form = SubscriptionForm(request.POST, user=request.user)
        if form.is_valid():
            subscription = form.save(commit=False)
            subscription.user = request.user
            subscription.save()
            return redirect('tracker:user_subscriptions')
    else:
        form = SubscriptionForm(user=request.user)

    subscriptions = Subscription.objects.filter(user=request.user)
    return render(request, 'add_subscription.html', {'form': form, 'subscriptions': subscriptions, 'category_choices': category_choices})

@login_required
def edit_subscription(request, subscription_id):
    # Get the subscription object or raise a 404 if not found
    category_choices = Subscription.load_choices('category.json', request.user.language)
    subscription = get_object_or_404(Subscription, id=subscription_id, user=request.user)

    # If the form is submitted
    if request.method == 'POST':
        form = SubscriptionForm(request.POST, instance=subscription, user=request.user)
        if form.is_valid():
            form.save()
            return redirect('tracker:user_subscriptions')
    else:
        form = SubscriptionForm(instance=subscription, user=request.user)

    return render(request, 'edit_subscription.html', {
        'form': form,
        'subscription': subscription,
        'category_choices': category_choices,
    })

@login_required
def renew_subscription(request, pk):
    subscription = get_object_or_404(Subscription, pk=pk, user=request.user)

    if request.method == 'POST':
        subscription.renew()
        if subscription.category == 'salary':
            Transaction.objects.create(
                user=subscription.user,
                category=subscription.category,
                amount=subscription.amount,
                description=subscription.name,
                transaction_type='add',
                date=subscription.get_next_transaction_date(),
            )
        else:
            Transaction.objects.create(
                user=subscription.user,
                category=subscription.category,
                amount=subscription.amount,
                description=subscription.name,
                transaction_type='expense',
                date=subscription.get_next_transaction_date(),
            )
        return redirect('tracker:dashboard')  # Redirect to the dashboard or another page


@login_required
def cancel_subscription(request, pk):
    subscription = get_object_or_404(Subscription, pk=pk, user=request.user)
    if request.method == 'POST':
        subscription.cancel()
        return redirect('tracker:dashboard')


@login_required
def user_subscriptions(request):
    # Fetch all subscriptions that belong to the logged-in user
    subscriptions = Subscription.objects.filter( user=request.user, is_active=True)
    subscription_totals = {
        row['periodicity']: row['total']
        for row in (
            Subscription.objects
            .filter(~Q(category='salary'), user=request.user, is_active=True)
            .values('periodicity')
            .annotate(total=coalesced_sum('amount'))
        )
    }
    
    # Calculate monthly and annual expected spend
    daily_spend = subscription_totals.get('daily', ZERO) * 30
    weekly_spend = subscription_totals.get('weekly', ZERO) * 4
    monthly_spend = subscription_totals.get('monthly', ZERO)
    annual_spend = subscription_totals.get('annually', ZERO) / Decimal("12")

    # Calculate annual total spend (monthly spend + annual subscriptions)
    weekly_spend += daily_spend
    monthly_spend += weekly_spend
    total_annual_spend = monthly_spend * 12 + annual_spend

    return render(request, 'list_subscriptions.html', {
        'subscriptions': subscriptions,
        'daily_spend': daily_spend,
        'weekly_spend': weekly_spend,
        'monthly_spend': monthly_spend,
        'annual_spend': annual_spend,
        'total_annual_spend': total_annual_spend,
    })


@login_required
def delete_subscription(request, subscription_id):
    subscription = get_object_or_404(Subscription, id=subscription_id, user=request.user)
    
    if request.method == 'POST':
        subscription.delete()
        return redirect('tracker:user_subscriptions')  # Redirect to subscription list or desired page

    return render(request, 'delete_subscription.html', {'subscription': subscription})

@login_required
def export_transactions(request, interval):
    try:
        today = now().date()
        # Get the start and end dates based on the interval
        if interval == 'current_month':
            start_date = today.replace(day=1)
            end_date = today
        elif interval == 'current_year':
            start_date = today.replace(month=1, day=1)
            end_date = today
        elif interval == 'last_year':
            start_date = today.replace(year=today.year - 1, month=1, day=1)
            end_date = today.replace(year=today.year - 1, month=12, day=31)
        elif interval == 'last_month':
            if today.month == 1:
                start_date = today.replace(year=today.year - 1, month=12, day=1)
                end_date = today.replace(year=today.year - 1, month=12, day=31)
            else:
                start_date = today.replace(month=today.month - 1, day=1)
                end_date = today.replace(day=1) - timedelta(days=1)
        elif interval == 'selected':
            start_date_str = request.GET.get('start') or request.session.get('start_date')
            end_date_str = request.GET.get('end') or request.session.get('end_date')
            if not start_date_str or not end_date_str:
                return HttpResponse("Both start and end dates are required for 'selected' interval.", status=400)
            try:
                start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
                end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
            except ValueError:
                return HttpResponse("Invalid date format. Use YYYY-MM-DD.", status=400)
        else:
            return HttpResponse("Invalid interval provided.", status=400)

        # Filter transactions and contributions based on the interval
        transactions = Transaction.objects.filter(
            user=request.user,
            date__date__gte=start_date,
            date__date__lte=end_date,
            team__isnull=True
        ).order_by('-date')

        contributions = Contribution.objects.filter(
            user=request.user,
            excluded=False,
            transaction__date__date__gte=start_date,
            transaction__date__date__lte=end_date
        ).select_related('transaction').order_by('transaction__date')

        # Combine and sort transactions and contributions
        full_list_transactions = list(transactions) + list(contributions)
        transactions = sorted(
            full_list_transactions,
            key=lambda x: x.date if isinstance(x, Transaction) else x.transaction.date,
            reverse=True
        )

        # Create a workbook and sheet
        wb = Workbook()
        ws = wb.active
        ws.title = "Transactions"

        # Write headers
        headers = ['Description', 'Amount', 'Category', 'Date', 'Transaction Type']
        ws.append(headers)

        # Write data
        for item in transactions:
            # Ensure the date is naive (removing tzinfo if it's timezone-aware)
            date_value = item.date if isinstance(item, Transaction) else item.transaction.date
            if date_value.tzinfo:
                date_value = localtime(date_value).replace(tzinfo=None)

            row = [
                item.description if isinstance(item, Transaction) else item.transaction.description,
                item.amount if isinstance(item, Transaction) else item.transaction.amount,
                item.category if isinstance(item, Transaction) else item.transaction.category,
                date_value.strftime("%d/%m/%Y"),
                item.transaction_type if isinstance(item, Transaction) else item.transaction.transaction_type,
            ]
            ws.append(row)

        # Set column widths for better readability
        for col in range(1, len(headers) + 1):
            col_letter = get_column_letter(col)
            max_length = 0
            for row in ws.iter_rows(min_col=col, max_col=col):
                for cell in row:
                    try:
                        if len(str(cell.value)) > max_length:
                            max_length = len(str(cell.value))
                    except:
                        pass
            ws.column_dimensions[col_letter].width = max_length + 2

        # Create an HTTP response with the Excel file
        response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = f'attachment; filename="transactions_{interval}.xlsx"'

        # Save the workbook to the response
        wb.save(response)
        return response

    except Exception as e:
        return HttpResponse(f"An error occurred: {e}", status=500)


@login_required
def graphs(request):
    current_year = datetime.now().year

    transaction_totals = {
        row['transaction_type']: row['total']
        for row in totals_by_type(
            Transaction.objects.filter(user=request.user, team__isnull=True, date__year=current_year),
            'transaction_type',
        )
    }
    contribution_totals = {
        row['transaction__transaction_type']: row['total']
        for row in totals_by_type(
            Contribution.objects.filter(user=request.user, transaction__date__year=current_year, excluded=False),
            'transaction__transaction_type',
        )
    }

    total_income = transaction_totals.get('add', ZERO) + contribution_totals.get('add', ZERO)
    total_expense = transaction_totals.get('expense', ZERO) + contribution_totals.get('expense', ZERO)

    profit = total_income - total_expense
    profit_ratio = (profit / total_income) * 100 if total_income > 0 else 0

    return render(request, 'graphs.html', {
        'total_income': total_income,
        'total_expense': total_expense,
        'profit': profit,
        'profit_ratio': profit_ratio
    })


@login_required
def get_monthly_balance_data(request):
    current_year = datetime.now().year

    monthly_balance = {month: {'income': ZERO, 'expense': ZERO} for month in range(1, 13)}

    transaction_rows = (
        Transaction.objects
        .filter(user=request.user, team__isnull=True, date__year=current_year)
        .annotate(month=ExtractMonth('date'))
        .values('month', 'transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )
    contribution_rows = (
        Contribution.objects
        .filter(user=request.user, transaction__date__year=current_year, excluded=False)
        .annotate(month=ExtractMonth('transaction__date'))
        .values('month', 'transaction__transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )

    for row in transaction_rows:
        bucket = 'income' if row['transaction_type'] == 'add' else 'expense'
        monthly_balance[row['month']][bucket] += row['total']

    for row in contribution_rows:
        bucket = 'income' if row['transaction__transaction_type'] == 'add' else 'expense'
        monthly_balance[row['month']][bucket] += row['total']

    balance_data = [
        {
            'month': datetime(current_year, month, 1).strftime('%b'),
            'income': monthly_balance[month]['income'],
            'expense': monthly_balance[month]['expense'],
        }
        for month in range(1, 13)
    ]

    return JsonResponse(balance_data, safe=False)


@login_required
def get_expense_per_category(request):

    current_year = datetime.now().year

    category_expenses = defaultdict(lambda: ZERO)

    transaction_rows = (
        Transaction.objects
        .filter(user=request.user, team__isnull=True, date__year=current_year, transaction_type='expense')
        .values('category')
        .annotate(total=coalesced_sum('amount'))
    )
    contribution_rows = (
        Contribution.objects
        .filter(
            user=request.user,
            transaction__date__year=current_year,
            transaction__transaction_type='expense',
            excluded=False,
        )
        .values('transaction__category')
        .annotate(total=coalesced_sum('amount'))
    )

    for row in transaction_rows:
        category_expenses[row['category']] += row['total']
    for row in contribution_rows:
        category_expenses[row['transaction__category']] += row['total']

    expense_data = [
        {
            'category': category,
            'expense': float(amount),
        }
        for category, amount in category_expenses.items()
    ]

    return JsonResponse(expense_data, safe=False)




@login_required
def team_details(request, team_code):
    team = get_object_or_404(Team.objects.prefetch_related('users'), team_code=team_code)
    team_members = list(team.users.all())
    if request.user not in team_members:
        return HttpResponseForbidden("You are not allowed to view this team's details.")
    focus_target = (request.GET.get('focus') or '').strip()

    if model_table_exists(TeamExpenseAlert):
        try:
            TeamExpenseAlert.objects.filter(
                team=team,
                recipient=request.user,
                is_read=False,
            ).update(is_read=True)
        except (ProgrammingError, OperationalError):
            pass

    members, balances, pair_debts = build_team_debt_snapshot(team)
    member_relations = build_member_relations_for_user(request.user, members, pair_debts)
    total_you_owe = sum((entry['you_owe'] for entry in member_relations), ZERO)
    total_owes_you = sum((entry['owes_you'] for entry in member_relations), ZERO)

    settlement_plan = build_settlement_plan(members, balances)
    my_outgoing_settlements = [row for row in settlement_plan if row['from_user'].id == request.user.id]
    my_incoming_settlements = [row for row in settlement_plan if row['to_user'].id == request.user.id]

    settlement_store_ready = settlement_storage_ready()
    pending_incoming_confirmations = []
    pending_outgoing_confirmations = []
    settlement_history_rows = []
    if settlement_store_ready:
        try:
            recent_settlements = (
                TeamSettlement.objects
                .filter(team=team)
                .select_related('from_user', 'to_user', 'confirmed_by')
                .order_by('-created_at')[:25]
            )
            settlement_history_rows = [
                {
                    'id': settlement.id,
                    'anchor': f"settlement-{settlement.id}",
                    'from_user_id': settlement.from_user_id,
                    'to_user_id': settlement.to_user_id,
                    'from_username': settlement.from_user.username,
                    'to_username': settlement.to_user.username,
                    'amount': settlement.amount,
                    'created_at': settlement.created_at,
                    'note': settlement.note,
                    'status': settlement.status,
                    'confirmed_at': settlement.confirmed_at,
                    'confirmed_by_username': settlement.confirmed_by.username if settlement.confirmed_by else "",
                }
                for settlement in recent_settlements
            ]
            pending_incoming_confirmations = [
                row for row in settlement_history_rows
                if row['status'] == TeamSettlement.STATUS_PENDING and row['to_user_id'] == request.user.id
            ]
            pending_outgoing_confirmations = [
                row for row in settlement_history_rows
                if row['status'] == TeamSettlement.STATUS_PENDING and row['from_user_id'] == request.user.id
            ]
        except (ProgrammingError, OperationalError):
            settlement_history_rows = []
            pending_incoming_confirmations = []
            pending_outgoing_confirmations = []

    split_transactions = (
        Transaction.objects
        .filter(team=team, transaction_type='expense')
        .select_related('user')
        .prefetch_related(
            Prefetch(
                'contributions',
                queryset=Contribution.objects.filter(excluded=False).select_related('user').order_by('id'),
            )
        )
        .order_by('-date')
    )

    paginator = Paginator(split_transactions, 10)
    page_number = request.GET.get('page')
    split_records_page = paginator.get_page(page_number)

    split_records = []
    for transaction in split_records_page.object_list:
        contributions = list(transaction.contributions.all())
        paid_marker = next((row for row in contributions if row.paid), None)
        payer_user = paid_marker.user if paid_marker else transaction.user
        description = str(transaction.description or '')
        is_compat_settlement = description.startswith("Settlement:")

        if is_compat_settlement:
            payload = description.replace("Settlement:", "", 1).strip()
            from_username = payer_user.username
            to_username = ""
            note = ""
            if "->" in payload:
                left, right = payload.split("->", 1)
                from_username = left.strip() or from_username
                rhs = right.strip()
                if rhs.endswith(")") and "(" in rhs:
                    raw_to, raw_note = rhs.rsplit("(", 1)
                    to_username = raw_to.strip()
                    note = raw_note[:-1].strip()
                else:
                    to_username = rhs
            else:
                to_username = "Unknown"

            settlement_history_rows.append({
                'id': None,
                'anchor': None,
                'from_user_id': None,
                'to_user_id': None,
                'from_username': from_username,
                'to_username': to_username,
                'amount': as_money(transaction.amount or ZERO),
                'created_at': transaction.date,
                'note': note,
                'status': TeamSettlement.STATUS_CONFIRMED,
                'confirmed_at': transaction.date,
                'confirmed_by_username': "",
            })
            continue

        lines = []
        for row in contributions:
            amount = as_money(row.amount or ZERO)
            if amount <= ZERO or row.user_id == payer_user.id:
                continue
            lines.append({
                'debtor': row.user.username,
                'creditor': payer_user.username,
                'amount': amount,
                'is_pending': not row.paid,
            })

        split_records.append({
            'transaction': transaction,
            'anchor': f"expense-{transaction.transaction_hash}",
            'payer_username': payer_user.username,
            'total_amount': as_money(transaction.amount or ZERO),
            'lines': lines,
        })

    settlement_history_rows.sort(key=lambda row: row['created_at'], reverse=True)
    settlement_history_rows = settlement_history_rows[:25]

    return render(request, 'team_details.html', {
        'team': team,
        'split_records': split_records,
        'split_records_page': split_records_page,
        'member_relations': member_relations,
        'total_you_owe': total_you_owe,
        'total_owes_you': total_owes_you,
        'my_outgoing_settlements': my_outgoing_settlements,
        'my_incoming_settlements': my_incoming_settlements,
        'pending_incoming_confirmations': pending_incoming_confirmations,
        'pending_outgoing_confirmations': pending_outgoing_confirmations,
        'settlement_history_rows': settlement_history_rows,
        'settlement_store_ready': settlement_store_ready,
        'focus_target': focus_target,
        'team_members': team_members,
    })


@login_required
def record_team_settlement(request, team_code):
    team = get_object_or_404(Team.objects.prefetch_related('users'), team_code=team_code)
    if request.user not in team.users.all():
        return HttpResponseForbidden("You are not allowed to settle balances in this team.")

    if request.method != 'POST':
        return redirect('tracker:team_details', team_code=team.team_code)

    to_user_id = request.POST.get('to_user')
    amount = parse_decimal_input(request.POST.get('amount'))
    note = (request.POST.get('note') or '').strip()

    to_user = team.users.filter(id=to_user_id).first()
    if to_user is None:
        messages.error(request, "Please choose a valid teammate.")
        return redirect('tracker:team_details', team_code=team.team_code)
    if to_user.id == request.user.id:
        messages.error(request, "You cannot settle with yourself.")
        return redirect('tracker:team_details', team_code=team.team_code)
    if amount is None or amount <= ZERO:
        messages.error(request, "Please enter a valid settlement amount.")
        return redirect('tracker:team_details', team_code=team.team_code)

    _, _, pair_debts = build_team_debt_snapshot(team)
    outstanding = as_money(
        pair_debts[(request.user.id, to_user.id)] - pair_debts[(to_user.id, request.user.id)]
    )
    if outstanding <= ZERO:
        messages.error(request, f"You do not currently owe {to_user.username}.")
        return redirect('tracker:team_details', team_code=team.team_code)

    settlement_store_ready = settlement_storage_ready()
    max_payable = outstanding
    if settlement_store_ready:
        try:
            pending_outgoing_total = (
                TeamSettlement.objects
                .filter(
                    team=team,
                    from_user=request.user,
                    to_user=to_user,
                    status=TeamSettlement.STATUS_PENDING,
                )
                .aggregate(total=coalesced_sum('amount'))['total']
            )
            max_payable = as_money(outstanding - (pending_outgoing_total or ZERO))
        except (ProgrammingError, OperationalError):
            max_payable = outstanding
        if max_payable <= ZERO:
            messages.error(
                request,
                f"You already have pending settlements to {to_user.username}. Wait for confirmation first.",
            )
            return redirect('tracker:team_details', team_code=team.team_code)

    if amount > max_payable:
        messages.error(
            request,
            f"Maximum payable amount to {to_user.username} is {max_payable}.",
        )
        return redirect('tracker:team_details', team_code=team.team_code)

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
            # Fallback path when TeamSettlement migrations are not yet applied:
            # create a synthetic shared expense entry that offsets pair debt.
            description = f"Settlement: {request.user.username} -> {to_user.username}"
            if note:
                description = f"{description} ({note[:80]})"
            settlement_tx = Transaction.objects.create(
                user=request.user,
                description=description[:255],
                amount=amount,
                category='other',
                transaction_type='expense',
                team=team,
            )
            Contribution.objects.create(
                transaction=settlement_tx,
                user=request.user,
                amount=ZERO,
                paid=True,
                excluded=False,
            )
            Contribution.objects.create(
                transaction=settlement_tx,
                user=to_user,
                amount=amount,
                paid=False,
                excluded=False,
            )

    if settlement_store_ready:
        messages.success(
            request,
            f"Payment recorded. Waiting for {to_user.username} to confirm receipt.",
        )
    else:
        messages.success(request, "Settlement recorded (compatibility mode).")
    return redirect('tracker:team_details', team_code=team.team_code)


@login_required
def confirm_team_settlement_receipt(request, team_code, settlement_id):
    team = get_object_or_404(Team.objects.prefetch_related('users'), team_code=team_code)
    if request.user not in team.users.all():
        return HttpResponseForbidden("You are not allowed to confirm settlements in this team.")
    if request.method != 'POST':
        return redirect('tracker:team_details', team_code=team.team_code)

    if not settlement_storage_ready():
        messages.error(request, "Settlement storage is not ready yet. Please run migrations.")
        return redirect('tracker:team_details', team_code=team.team_code)

    settlement = get_object_or_404(
        TeamSettlement.objects.select_related('from_user', 'to_user'),
        pk=settlement_id,
        team=team,
    )

    if settlement.to_user_id != request.user.id:
        messages.error(request, "Only the receiving member can confirm settlement receipt.")
        return redirect('tracker:team_details', team_code=team.team_code)

    if settlement.status == TeamSettlement.STATUS_CONFIRMED:
        messages.info(request, "This settlement is already confirmed.")
        return redirect('tracker:team_details', team_code=team.team_code)

    settlement.status = TeamSettlement.STATUS_CONFIRMED
    settlement.confirmed_at = now()
    settlement.confirmed_by = request.user
    settlement.save(update_fields=['status', 'confirmed_at', 'confirmed_by'])
    messages.success(
        request,
        f"Settlement from {settlement.from_user.username} confirmed as received.",
    )
    return redirect(
        f"{reverse('tracker:team_details', args=[team.team_code])}?focus=settlement-{settlement.id}#settlement-{settlement.id}"
    )


@login_required
def notifications_center(request):
    allowed_filters = {'all', 'unread', 'expenses', 'settlements'}
    active_filter = (request.GET.get('filter') or 'all').strip().lower()
    if active_filter not in allowed_filters:
        active_filter = 'all'

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'mark_read' and model_table_exists(TeamExpenseAlert):
            alert_id = request.POST.get('alert_id')
            try:
                TeamExpenseAlert.objects.filter(
                    id=alert_id,
                    recipient=request.user,
                    is_read=False,
                ).update(is_read=True)
            except (ProgrammingError, OperationalError):
                pass
        elif action == 'mark_all_read' and model_table_exists(TeamExpenseAlert):
            try:
                TeamExpenseAlert.objects.filter(
                    recipient=request.user,
                    is_read=False,
                ).update(is_read=True)
            except (ProgrammingError, OperationalError):
                pass
        return redirect(f"{reverse('tracker:notifications_center')}?filter={active_filter}")

    feed_items = []
    unread_expense_count = 0
    pending_settlement_confirmations_count = 0

    expense_alerts = []
    if model_table_exists(TeamExpenseAlert):
        try:
            alerts_qs = (
                TeamExpenseAlert.objects
                .filter(recipient=request.user)
                .select_related('team', 'actor', 'transaction')
                .order_by('-created_at')
            )
            unread_expense_count = alerts_qs.filter(is_read=False).count()
            if active_filter == 'unread':
                alerts_qs = alerts_qs.filter(is_read=False)
            expense_alerts = list(alerts_qs[:120])
        except (ProgrammingError, OperationalError):
            expense_alerts = []
            unread_expense_count = 0

    if active_filter in {'all', 'unread', 'expenses'}:
        for alert in expense_alerts:
            expense_anchor = f"expense-{alert.transaction.transaction_hash}"
            feed_items.append({
                'kind': 'expense',
                'created_at': alert.created_at,
                'is_unread': not alert.is_read,
                'team_name': alert.team.name,
                'actor_username': alert.actor.username,
                'transaction_description': str(alert.transaction.description or ""),
                'amount': as_money(alert.transaction.amount or ZERO),
                'deep_link': (
                    f"{reverse('tracker:team_details', args=[alert.team.team_code])}"
                    f"?focus={expense_anchor}#{expense_anchor}"
                ),
                'alert_id': alert.id,
                'can_mark_read': not alert.is_read,
            })

    settlement_items = []
    if settlement_storage_ready():
        try:
            settlements_qs = (
                TeamSettlement.objects
                .filter(Q(from_user=request.user) | Q(to_user=request.user))
                .select_related('team', 'from_user', 'to_user', 'confirmed_by')
                .order_by('-created_at')
            )
            pending_settlement_confirmations_count = settlements_qs.filter(
                to_user=request.user,
                status=TeamSettlement.STATUS_PENDING,
            ).count()
            if active_filter == 'unread':
                settlements_qs = settlements_qs.filter(
                    to_user=request.user,
                    status=TeamSettlement.STATUS_PENDING,
                )
            settlement_items = list(settlements_qs[:120])
        except (ProgrammingError, OperationalError):
            settlement_items = []
            pending_settlement_confirmations_count = 0

    if active_filter in {'all', 'unread', 'settlements'}:
        for settlement in settlement_items:
            settlement_anchor = f"settlement-{settlement.id}"
            is_incoming = settlement.to_user_id == request.user.id
            is_pending = settlement.status == TeamSettlement.STATUS_PENDING

            feed_items.append({
                'kind': 'settlement',
                'created_at': settlement.created_at,
                'is_unread': is_pending and is_incoming,
                'team_name': settlement.team.name,
                'from_username': settlement.from_user.username,
                'to_username': settlement.to_user.username,
                'amount': as_money(settlement.amount or ZERO),
                'deep_link': (
                    f"{reverse('tracker:team_details', args=[settlement.team.team_code])}"
                    f"?focus={settlement_anchor}#{settlement_anchor}"
                ),
                'settlement_id': settlement.id,
                'team_code': settlement.team.team_code,
                'can_confirm': is_pending and is_incoming,
                'status': settlement.status,
                'is_pending': is_pending,
                'is_incoming': is_incoming,
            })

    feed_items.sort(key=lambda item: item['created_at'], reverse=True)
    paginator = Paginator(feed_items, 20)
    page_number = request.GET.get('page', 1)
    feed_page = paginator.get_page(page_number)

    unread_total_count = unread_expense_count + pending_settlement_confirmations_count
    return render(request, 'notifications_center.html', {
        'active_filter': active_filter,
        'feed_page': feed_page,
        'unread_expense_count': unread_expense_count,
        'pending_settlement_confirmations_count': pending_settlement_confirmations_count,
        'unread_total_count': unread_total_count,
    })
