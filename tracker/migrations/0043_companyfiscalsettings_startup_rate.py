from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tracker", "0042_update_portugal_tax_defaults"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyfiscalsettings",
            name="irc_startup_reduced_rate",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("12.50"),
                max_digits=5,
            ),
        ),
    ]
