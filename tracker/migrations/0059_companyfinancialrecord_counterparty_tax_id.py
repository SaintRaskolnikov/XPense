from django.db import migrations
import encrypted_model_fields.fields


class Migration(migrations.Migration):

    dependencies = [
        ("tracker", "0058_repair_employee_paid_expense_balances"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyfinancialrecord",
            name="counterparty_tax_id",
            field=encrypted_model_fields.fields.EncryptedCharField(blank=True, max_length=32),
        ),
    ]
