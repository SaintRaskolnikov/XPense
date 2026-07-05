import json
import os
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import authenticate, login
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
    CompanyMembership,
    CompanyProfile,
    Contribution,
    Subscription,
    TeamExpenseAlert,
    TeamSettlement,
    Transaction,
)
from user.forms import CustomUserCreationForm

from .schemas import HEALTH_EXAMPLE
from .serializers import BootstrapSerializer, PersonalDashboardSerializer

ZERO = Decimal("0.00")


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
