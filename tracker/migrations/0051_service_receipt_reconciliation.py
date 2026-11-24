import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def migrate_receipt_amounts(apps, schema_editor):
    Receipt = apps.get_model("tracker", "CompanyServiceReceipt")
    Record = apps.get_model("tracker", "CompanyFinancialRecord")
    BankLine = apps.get_model("tracker", "CompanyBankStatementLine")
    for receipt in Receipt.objects.using(schema_editor.connection.alias).select_related("record").iterator():
        receipt.amount = receipt.record.total_amount
        receipt.created_record = True
        receipt.record_id_snapshot = receipt.record_id
        receipt.save(update_fields=["amount", "created_record", "record_id_snapshot"])
        if not BankLine.objects.using(schema_editor.connection.alias).filter(matched_record_id=receipt.record_id, status="matched").exists():
            Record.objects.using(schema_editor.connection.alias).filter(pk=receipt.record_id).update(bank_reconciled_at=None)


class Migration(migrations.Migration):
    dependencies = [
        ("tracker", "0050_companyservice_companyserviceprocedure_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="companyservicereceipt", name="amount",
            field=models.DecimalField(decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="companyservicereceipt", name="created_record",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="companyservicereceipt", name="record_id_snapshot",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="companyservicereceipt", name="voided_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="companyservicereceipt", name="voided_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL),
        ),
        migrations.RunPython(migrate_receipt_amounts, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="companyservicereceipt", name="amount",
            field=models.DecimalField(decimal_places=2, max_digits=12),
        ),
        migrations.AlterField(
            model_name="companyservicereceipt", name="record",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.RESTRICT, related_name="service_receipts", to="tracker.companyfinancialrecord"),
        ),
        migrations.AlterField(
            model_name="companyservicereceipt", name="bank_account",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.RESTRICT, related_name="service_receipts", to="tracker.companybankaccount"),
        ),
        migrations.AddConstraint(
            model_name="companyservicereceipt",
            constraint=models.CheckConstraint(condition=models.Q(amount__gt=0), name="company_service_receipt_positive"),
        ),
    ]
