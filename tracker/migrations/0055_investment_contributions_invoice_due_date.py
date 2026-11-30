import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tracker", "0054_companyserviceprocedure_patient_reference_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyserviceinvoice",
            name="due_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="PersonalInvestmentContribution",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14)),
                ("contribution_date", models.DateField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("investment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="contributions", to="tracker.personalinvestment")),
            ],
            options={
                "ordering": ["-contribution_date", "-id"],
                "indexes": [models.Index(fields=["investment", "contribution_date"], name="tracker_per_invest_63cebb_idx")],
            },
        ),
    ]
