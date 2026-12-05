from django.db import migrations
from django.db.models import Exists, OuterRef


def reset_unmatched_payroll_reconciliation(apps, schema_editor):
    CompanyFinancialRecord = apps.get_model("tracker", "CompanyFinancialRecord")
    CompanyBankStatementLine = apps.get_model("tracker", "CompanyBankStatementLine")
    CompanyBankStatementAllocation = apps.get_model("tracker", "CompanyBankStatementAllocation")

    matched_lines = CompanyBankStatementLine.objects.filter(
        matched_record_id=OuterRef("pk"),
        status="matched",
    )
    allocations = CompanyBankStatementAllocation.objects.filter(record_id=OuterRef("pk"))
    (
        CompanyFinancialRecord.objects
        .filter(calculation_source="payroll_net")
        .filter(bank_reconciled_at__isnull=False)
        .annotate(has_matched_line=Exists(matched_lines), has_allocation=Exists(allocations))
        .filter(has_matched_line=False, has_allocation=False)
        .update(bank_reconciled_at=None)
    )


class Migration(migrations.Migration):
    dependencies = [
        ("tracker", "0069_companyemployee_hourly_contract_fields"),
    ]

    operations = [
        migrations.RunPython(reset_unmatched_payroll_reconciliation, migrations.RunPython.noop),
    ]

