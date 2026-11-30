import django.db.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tracker", "0055_investment_contributions_invoice_due_date"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyserviceinvoice",
            name="base_amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AlterField(
            model_name="companyserviceinvoiceitem",
            name="amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.RemoveConstraint(
            model_name="companyserviceinvoiceitem",
            name="company_service_invoice_item_positive",
        ),
        migrations.AddConstraint(
            model_name="companyserviceinvoiceitem",
            constraint=models.CheckConstraint(
                condition=models.Q(amount__isnull=True) | models.Q(amount__gt=0),
                name="company_service_invoice_item_positive",
            ),
        ),
    ]
