from decimal import Decimal

from django.db import migrations, models


def correct_default_tax_exempt_mileage_rate(apps, schema_editor):
    CompanyFiscalSettings = apps.get_model("tracker", "CompanyFiscalSettings")
    database = schema_editor.connection.alias
    CompanyFiscalSettings.objects.using(database).filter(
        fiscal_year__gte=2025,
        mileage_tax_exempt_rate_per_km=Decimal("0.4000"),
    ).update(mileage_tax_exempt_rate_per_km=Decimal("0.3600"))


class Migration(migrations.Migration):

    dependencies = [
        ("tracker", "0043_companyfiscalsettings_startup_rate"),
    ]

    operations = [
        migrations.AlterField(
            model_name="companyfiscalsettings",
            name="mileage_tax_exempt_rate_per_km",
            field=models.DecimalField(
                decimal_places=4,
                default=Decimal("0.3600"),
                max_digits=8,
            ),
        ),
        migrations.RunPython(
            correct_default_tax_exempt_mileage_rate,
            migrations.RunPython.noop,
        ),
    ]
