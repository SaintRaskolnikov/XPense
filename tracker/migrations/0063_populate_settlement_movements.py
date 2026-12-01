from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import migrations
from encrypted_model_fields.fields import decrypt_str


def create_historical_settlement_movements(apps, schema_editor):
    Record = apps.get_model("tracker", "CompanyFinancialRecord")
    Account = apps.get_model("tracker", "CompanyBankAccount")
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    db = schema_editor.connection.alias
    records = Record.objects.using(db).exclude(settlement_history=[]).iterator()
    for record in records:
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(
                f"SELECT description FROM {schema_editor.quote_name(Record._meta.db_table)} WHERE id = %s",
                [record.pk],
            )
            description = decrypt_str(cursor.fetchone()[0])
        remaining = record.total_amount - (record.previously_settled_amount or Decimal("0"))
        if remaining < 0 or (record.previously_settled_amount or Decimal("0")) < 0:
            raise ValueError(f"Invalid previous settlement amount for movement {record.pk}")
        for index, item in enumerate(record.settlement_history):
            amount = Decimal(item["amount"])
            payment_date = date.fromisoformat(item["date"])
            account_id = item["bank_account_id"]
            if not amount.is_finite() or amount <= 0 or amount.quantize(Decimal("0.01")) != amount or not Account.objects.using(db).filter(pk=account_id, profile_id=record.profile_id).exists():
                raise ValueError(f"Invalid settlement history for movement {record.pk}, installment {index + 1}")
            remaining -= amount
            actor_id = item.get("created_by_id")
            if actor_id and not User.objects.using(db).filter(pk=actor_id).exists():
                actor_id = None
            movement, created = Record.objects.using(db).get_or_create(
                settlement_parent_id=record.pk, settlement_index=index,
                defaults={
                    "profile_id": record.profile_id, "created_by_id": actor_id, "record_type": record.record_type,
                    "description": f"Parcela {index + 1} - {description}"[:220],
                    "counterparty_id": record.counterparty_id, "issue_date": payment_date, "payment_date": payment_date,
                    "total_amount": amount, "category": record.category, "cost_center": record.cost_center,
                    "vat_treatment": "not_subject", "bank_account_id": account_id, "project_id": record.project_id,
                    "document_id": record.document_id, "payment_method": record.payment_method, "payment_status": "paid",
                    "calculation_source": "partial_settlement", "calculation_source_id": record.pk,
                },
            )
            if not created and (
                movement.profile_id != record.profile_id or movement.record_type != record.record_type
                or movement.total_amount != amount or movement.payment_date != payment_date
                or movement.bank_account_id != account_id or movement.payment_status != "paid"
            ):
                raise ValueError(f"Existing installment differs from history for movement {record.pk}, installment {index + 1}")
        if remaining < 0:
            raise ValueError(f"Settlement history exceeds the total for movement {record.pk}")
        record.settlement_remaining = remaining
        record.save(using=db, update_fields=["settlement_remaining"])


class Migration(migrations.Migration):
    dependencies = [
        ("tracker", "0062_companybankstatementline_matched_settlement_index_and_more"),
    ]

    operations = [
        migrations.RunPython(create_historical_settlement_movements),
    ]
