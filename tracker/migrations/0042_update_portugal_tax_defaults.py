from django.db import migrations


PORTUGAL_2025_VEHICLE_RATES = {
    "vehicle_plugin_hybrid_low_cost": "2.50",
    "vehicle_plugin_hybrid_mid_cost": "7.50",
    "vehicle_plugin_hybrid_high_cost": "15.00",
    "vehicle_gnv_low_cost": "2.50",
    "vehicle_gnv_mid_cost": "7.50",
    "vehicle_gnv_high_cost": "15.00",
    "vehicle_electric_above_limit": "10.00",
}


def update_default_vehicle_rates(apps, schema_editor):
    CompanyFiscalSettings = apps.get_model("tracker", "CompanyFiscalSettings")
    database = schema_editor.connection.alias

    for settings in CompanyFiscalSettings.objects.using(database).all().iterator():
        try:
            fiscal_year = int(settings.fiscal_year)
        except (TypeError, ValueError):
            continue
        if fiscal_year < 2025:
            continue

        current_rates = settings.autonomous_taxation_rates
        if not isinstance(current_rates, dict):
            continue
        rates = dict(current_rates)
        changed = False
        if str(rates.get("vehicle_low_cost")) == "8.75":
            rates["vehicle_low_cost"] = "8.00"
            changed = True
        if str(rates.get("vehicle_high_cost")) == "35.00":
            rates["vehicle_high_cost"] = "32.00"
            changed = True
        for key, rate in PORTUGAL_2025_VEHICLE_RATES.items():
            if key not in rates:
                rates[key] = rate
                changed = True

        if changed:
            settings.autonomous_taxation_rates = rates
            settings.save(update_fields=["autonomous_taxation_rates"])


class Migration(migrations.Migration):

    dependencies = [
        ("tracker", "0041_alter_companydocument_extracted_total"),
    ]

    operations = [
        migrations.RunPython(update_default_vehicle_rates, migrations.RunPython.noop),
    ]
