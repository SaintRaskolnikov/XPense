from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models.deletion import ProtectedError

from .fiscal_portugal import fiscal_settings_snapshot
from .models import CompanyFinancialRecord, CompanyFiscalSettings


QR_INVOICE = "qr_invoice"
QR_WITHHOLDING = "qr_withholding"
ZERO = Decimal("0.00")


def withholding_due_date(record):
    settings = CompanyFiscalSettings.objects.filter(profile=record.profile).first()
    day = int(fiscal_settings_snapshot(settings)["taxDeadlineRules"]["withholding_day_next_month"])
    payment_date = record.payment_date or record.issue_date
    year = payment_date.year + (payment_date.month == 12)
    month = payment_date.month % 12 + 1
    return date(year, month, min(max(day, 1), monthrange(year, month)[1]))


def sync_qr_withholding(record):
    if record.calculation_source != QR_INVOICE:
        return
    liability = record.profile.financial_records.select_for_update().filter(
        calculation_source=QR_WITHHOLDING, calculation_source_id=record.pk,
    ).first()
    active = record.record_type == "expense" and record.payment_status == "paid" and record.withholding_amount > ZERO
    if liability and (liability.payment_status == "paid" or liability.bank_statement_lines.filter(status="matched").exists()):
        if not active or liability.total_amount != record.withholding_amount or liability.issue_date != (record.payment_date or record.issue_date):
            raise ValidationError("The withholding payment has already been paid or reconciled; its source amount and date cannot be changed.")
        return
    if not active:
        if liability:
            liability.delete()
        return
    due_date = withholding_due_date(record)
    values = {
        "record_type": "tax",
        "description": f"Retenção IRS - {record.invoice_number or record.pk}"[:220],
        "issue_date": record.payment_date or record.issue_date,
        "due_date": due_date,
        "scheduled_for": due_date,
        "amount_without_vat": record.withholding_amount,
        "total_amount": record.withholding_amount,
        "category": "Retenção na fonte IRS",
        "notes": f"Autoridade Tributária - movimento de origem #{record.pk}",
        "document": record.document,
        "project": record.project,
    }
    if liability:
        for key, value in values.items():
            setattr(liability, key, value)
        liability.save(update_fields=[*values, "updated_at"])
    else:
        CompanyFinancialRecord.objects.create(
            profile=record.profile,
            created_by=record.created_by,
            calculation_source=QR_WITHHOLDING,
            calculation_source_id=record.pk,
            payment_status="unpaid",
            accounting_status="to_review",
            is_scheduled=True,
            **values,
        )


def delete_qr_withholding_for_record(record):
    if record.calculation_source == QR_WITHHOLDING:
        raise ProtectedError("Remove the withholding through its source movement.", [record])
    if record.calculation_source != QR_INVOICE:
        return
    liability = record.profile.financial_records.select_for_update().filter(
        calculation_source=QR_WITHHOLDING, calculation_source_id=record.pk,
    ).first()
    if liability:
        if liability.payment_status == "paid" or liability.bank_statement_lines.filter(status="matched").exists():
            raise ProtectedError("The withholding payment has already been paid or reconciled.", [record])
        liability.delete()
