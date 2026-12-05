from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("tracker", "0068_companyfinancialrecord_merged_reversed_balance_account_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyemployee",
            name="contractual_daily_hours",
            field=models.DecimalField(decimal_places=2, default=Decimal("8.00"), max_digits=5),
        ),
        migrations.AddField(
            model_name="companyemployee",
            name="contractual_weekly_hours",
            field=models.DecimalField(decimal_places=2, default=Decimal("40.00"), max_digits=5),
        ),
        migrations.AddField(
            model_name="companyemployee",
            name="employee_social_security_rate",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True),
        ),
        migrations.AddField(
            model_name="companyemployee",
            name="employer_social_security_rate",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True),
        ),
        migrations.AddField(
            model_name="companyemployee",
            name="subject_to_social_security",
            field=models.BooleanField(default=True),
        ),
    ]
