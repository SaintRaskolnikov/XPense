import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
import encrypted_model_fields.fields


class Migration(migrations.Migration):

    dependencies = [
        ("tracker", "0064_companyobligationalertdismissal"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CompanyBankStatementAllocation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("line", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="allocations", to="tracker.companybankstatementline")),
                ("record", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="bank_statement_allocations", to="tracker.companyfinancialrecord")),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("line", "record"), name="tracker_company_statement_allocation_unique"),
                    models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="tracker_company_statement_allocation_positive"),
                ],
            },
        ),
        migrations.CreateModel(
            name="PersonalBankStatementLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("transaction_date", models.DateField()),
                ("label", encrypted_model_fields.fields.EncryptedCharField(max_length=220)),
                ("reference", encrypted_model_fields.fields.EncryptedCharField(blank=True, max_length=120)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("status", models.CharField(choices=[("unmatched", "Por reconciliar"), ("matched", "Criado"), ("ignored", "Ignorado")], default="unmatched", max_length=16)),
                ("import_fingerprint", models.CharField(max_length=64)),
                ("imported_at", models.DateTimeField(auto_now_add=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="bank_statement_lines", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-transaction_date", "-imported_at"],
                "constraints": [
                    models.UniqueConstraint(fields=("user", "import_fingerprint"), name="tracker_personal_statement_line_unique_import"),
                ],
            },
        ),
        migrations.CreateModel(
            name="PersonalBankStatementAllocation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("line", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="allocations", to="tracker.personalbankstatementline")),
                ("transaction", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="bank_statement_allocations", to="tracker.transaction")),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("line", "transaction"), name="tracker_personal_statement_allocation_unique"),
                    models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="tracker_personal_statement_allocation_positive"),
                ],
            },
        ),
    ]
