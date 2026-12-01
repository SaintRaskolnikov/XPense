from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils.timezone import localdate

from .models import CompanyBankAccount, CompanyExpenseReimbursement, CompanyFinancialRecord, CompanyReimbursementCorrection
from .views import execute_company_financial_record


class ReimbursementForm(forms.Form):
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    payment_date = forms.DateField()
    bank_account = forms.ModelChoiceField(queryset=CompanyBankAccount.objects.none())
    reference = forms.CharField(max_length=180, required=False)
    request_key = forms.UUIDField()

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["bank_account"].queryset = profile.bank_accounts.all()

    def clean_payment_date(self):
        value = self.cleaned_data["payment_date"]
        if value > localdate():
            raise forms.ValidationError("The reimbursement date cannot be in the future.")
        return value


def reimbursement_total(record):
    return record.reimbursements.filter(correction__isnull=True).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")


def employee_reimbursement_balances(profile):
    balances = {}
    expenses = (
        profile.financial_records
        .filter(record_type="expense", payment_status="paid", payer_employee__isnull=False)
        .select_related("payer_employee")
        .annotate(reimbursed=Sum("reimbursements__amount", filter=Q(reimbursements__correction__isnull=True)))
    )
    for expense in expenses:
        outstanding = expense.total_amount - (expense.reimbursed or Decimal("0.00"))
        if outstanding <= 0:
            continue
        entry = balances.setdefault(expense.payer_employee_id, {
            "employee": str(expense.payer_employee.name), "total": Decimal("0.00"), "expenses": [],
        })
        entry["total"] += outstanding
        entry["expenses"].append({
            "id": expense.pk, "description": str(expense.description), "outstanding": outstanding,
        })
    return list(balances.values())


def pending_mileage_reimbursements(profile):
    records = (
        profile.financial_records
        .filter(
            record_type="expense",
            calculation_source="mileage",
            payment_status__in=["issued", "sent", "unpaid", "partial", "overdue"],
        )
        .prefetch_related("mileage_calculations__employee")
        .order_by("due_date", "issue_date", "pk")
    )
    return [
        {
            "id": record.pk,
            "description": str(record.description),
            "employee": ", ".join(sorted({
                str(trip.employee.name) for trip in record.mileage_calculations.all()
            })) or record.cost_center,
            "outstanding": (
                record.total_amount - (record.previously_settled_amount or Decimal("0.00"))
                - sum((Decimal(item["amount"]) for item in record.settlement_history), Decimal("0.00"))
                if record.payment_status == "partial" and record.settlement_history
                else None if record.payment_status == "partial" else record.total_amount
            ),
        }
        for record in records
    ]


def record_reimbursement(profile, expense_id, user, data):
    form = ReimbursementForm(data, profile=profile)
    if not form.is_valid():
        return None, form
    with transaction.atomic():
        expense = profile.financial_records.select_for_update().filter(pk=expense_id).first()
        if expense is None:
            raise ValidationError("Expense not found.")
        values = form.cleaned_data
        existing = CompanyExpenseReimbursement.objects.filter(request_key=values["request_key"]).select_related("payment_record").first()
        if existing:
            if (
                existing.expense_id != expense.pk
                or existing.amount != values["amount"]
                or existing.payment_date != values["payment_date"]
                or existing.bank_account_id != values["bank_account"].pk
                or existing.reference != values["reference"]
            ):
                raise ValidationError("This reimbursement request has already been used.")
            return existing, form
        if expense.record_type != "expense" or not expense.payer_employee_id or expense.payment_status != "paid":
            raise ValidationError("Only a paid employee-funded expense can be reimbursed.")
        if values["amount"] > expense.total_amount - reimbursement_total(expense):
            raise ValidationError("The reimbursement exceeds the outstanding amount.")
        account = CompanyBankAccount.objects.select_for_update().get(pk=values["bank_account"].pk, profile=profile)
        payment = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=user,
            record_type="transfer",
            description=f"Employee reimbursement #{expense.pk}",
            issue_date=values["payment_date"],
            amount_without_vat=values["amount"],
            total_amount=values["amount"],
            category="Employee reimbursement",
            payment_method=values["reference"],
            bank_account=account,
            payment_status="unpaid",
            accounting_status="to_review",
            calculation_source="employee_reimbursement",
            calculation_source_id=expense.pk,
        )
        execute_company_financial_record(payment, payment_date=values["payment_date"])
        reimbursement = CompanyExpenseReimbursement.objects.create(
            request_key=values["request_key"], profile=profile, expense=expense, payment_record=payment, bank_account=account,
            created_by=user, amount=values["amount"], payment_date=values["payment_date"],
            reference=values["reference"],
        )
    return reimbursement, form


def correct_reimbursement(profile, expense_id, reimbursement_id, user, reason):
    reason = str(reason or "").strip()
    if not reason or len(reason) > 180:
        raise ValidationError("Provide a correction reason of at most 180 characters.")
    with transaction.atomic():
        expense = profile.financial_records.select_for_update().filter(pk=expense_id).first()
        if expense is None:
            raise ValidationError("Expense not found.")
        reimbursement = expense.reimbursements.select_for_update().filter(pk=reimbursement_id).first()
        if reimbursement is None:
            raise ValidationError("Reimbursement not found.")
        existing = CompanyReimbursementCorrection.objects.filter(reimbursement=reimbursement).first()
        if existing:
            if existing.reason != reason:
                raise ValidationError("This reimbursement was already corrected.")
            return existing
        account = CompanyBankAccount.objects.select_for_update().get(pk=reimbursement.bank_account_id, profile=profile)
        payment = CompanyFinancialRecord.objects.create(
            profile=profile, created_by=user, record_type="transfer",
            description=f"Correction of reimbursement #{reimbursement.pk}",
            issue_date=localdate(), amount_without_vat=reimbursement.amount,
            total_amount=reimbursement.amount, category="Employee reimbursement correction",
            bank_account=account, payment_status="unpaid", accounting_status="to_review",
            calculation_source="employee_reimbursement_correction", calculation_source_id=expense.pk,
        )
        execute_company_financial_record(payment, payment_date=localdate())
        return CompanyReimbursementCorrection.objects.create(
            profile=profile, reimbursement=reimbursement, payment_record=payment, created_by=user, reason=reason,
        )
