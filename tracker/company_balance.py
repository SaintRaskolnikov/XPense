from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import CompanyBankAccount
from .company_withholding import sync_qr_withholding


ZERO = Decimal("0.00")


def sync_manual_expense_balance(record):
    """Apply only the balance effect explicitly managed by this workflow."""
    if not record.balance_managed:
        return
    if record.settlement_history:
        return
    target_account_id = (
        record.bank_account_id
        if record.record_type in {"expense", "income", "payroll", "tax", "transfer"} and record.payment_status == "paid"
        and not record.payer_employee_id and not record.is_scheduled
        else None
    )
    amount = record.total_amount
    target_amount = (
        amount if record.record_type == "income" or record.calculation_source == "employee_reimbursement_correction" else -amount
    ) if target_account_id else ZERO
    if record.balance_account_id == target_account_id and record.balance_amount == target_amount:
        return
    if record.bank_statement_lines.filter(status="matched").exists():
        raise ValidationError("Unmatch the bank statement before changing the payer, amount or payment status.")
    account_ids = sorted({value for value in (record.balance_account_id, target_account_id) if value})
    accounts = {
        account.pk: account
        for account in CompanyBankAccount.objects.select_for_update().filter(
            profile_id=record.profile_id, pk__in=account_ids,
        ).order_by("pk")
    }
    if len(accounts) != len(account_ids):
        raise ValidationError("The payment account is not available for this company.")
    if record.balance_account_id:
        accounts[record.balance_account_id].current_balance -= record.balance_amount
    if target_account_id:
        accounts[target_account_id].current_balance += target_amount
    for account in accounts.values():
        account.save(update_fields=["current_balance"])
    record.balance_account_id = target_account_id
    record.balance_amount = target_amount
    record.save(update_fields=["balance_account", "balance_amount", "updated_at"])


def save_manual_expense(record, *, creating=False):
    with transaction.atomic():
        if creating:
            record.balance_managed = record.record_type == "expense" or (
                record.record_type == "income" and record.calculation_source == "qr_invoice"
            )
        record.save()
        sync_manual_expense_balance(record)
        sync_qr_withholding(record)
