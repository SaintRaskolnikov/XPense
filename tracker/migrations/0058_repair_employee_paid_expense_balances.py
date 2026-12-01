from decimal import Decimal

from django.db import migrations
from django.db.models import F, Sum


ZERO = Decimal("0.00")


def repair_employee_paid_expense_balances(apps, schema_editor):
    CompanyFinancialRecord = apps.get_model("tracker", "CompanyFinancialRecord")
    CompanyBankAccount = apps.get_model("tracker", "CompanyBankAccount")
    database = schema_editor.connection.alias

    # Undo balance effects explicitly tracked by the manual balance synchronizer.
    tracked_expenses = CompanyFinancialRecord.objects.using(database).filter(
        record_type="expense",
        payer_employee__isnull=False,
        balance_account__isnull=False,
    ).exclude(bank_statement_lines__status="matched").distinct()
    corrections = list(tracked_expenses.values("balance_account_id").annotate(
        amount=Sum("balance_amount"),
    ))

    # Capture these before clearing tracked balance markers so the same record
    # cannot be corrected twice by both recovery paths.
    executed_expenses = CompanyFinancialRecord.objects.using(database).filter(
        record_type="expense",
        payer_employee__isnull=False,
        bank_account__isnull=False,
        executed_at__isnull=False,
        balance_account__isnull=True,
    ).exclude(bank_statement_lines__status="matched").distinct()
    executed_totals = list(executed_expenses.values("bank_account_id").annotate(total=Sum("total_amount")))
    executed_ids = list(executed_expenses.values_list("pk", flat=True))

    for row in corrections:
        CompanyBankAccount.objects.using(database).filter(pk=row["balance_account_id"]).update(
            current_balance=F("current_balance") - (row["amount"] or ZERO),
        )
    tracked_expenses.update(
        balance_account=None,
        balance_amount=ZERO,
        executed_at=None,
        bank_reconciled_at=None,
    )

    # Older execution flows could debit the company account without setting the
    # explicit balance-account marker. Restore only unlinked employee expenses.
    for row in executed_totals:
        CompanyBankAccount.objects.using(database).filter(pk=row["bank_account_id"]).update(
            current_balance=F("current_balance") + (row["total"] or ZERO),
        )
    CompanyFinancialRecord.objects.using(database).filter(pk__in=executed_ids).update(
        executed_at=None, bank_reconciled_at=None,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("tracker", "0057_companyservice_employee"),
    ]

    operations = [
        migrations.RunPython(repair_employee_paid_expense_balances, migrations.RunPython.noop),
    ]
