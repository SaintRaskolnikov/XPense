import uuid
from datetime import date
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils.timezone import now


class ServiceReceiptMigrationTests(TransactionTestCase):
    def test_existing_receipts_keep_amount_and_only_matched_lines_stay_reconciled(self):
        executor = MigrationExecutor(connection)
        executor.migrate([("tracker", "0050_companyservice_companyserviceprocedure_and_more")])
        old = executor.loader.project_state([
            ("tracker", "0050_companyservice_companyserviceprocedure_and_more"),
            ("user", "0011_customuser_nif"),
        ]).apps
        try:
            User = old.get_model("user", "CustomUser")
            Profile = old.get_model("tracker", "CompanyProfile")
            Counterparty = old.get_model("tracker", "CompanyCounterparty")
            Account = old.get_model("tracker", "CompanyBankAccount")
            Service = old.get_model("tracker", "CompanyService")
            Record = old.get_model("tracker", "CompanyFinancialRecord")
            Receipt = old.get_model("tracker", "CompanyServiceReceipt")
            BankLine = old.get_model("tracker", "CompanyBankStatementLine")
            user = User.objects.create(username="migration-user")
            profile = Profile.objects.create(owner_id=user.pk, display_name="Test")
            entity = Counterparty.objects.create(profile_id=profile.pk, name="Hospital", kind="customer")
            account = Account.objects.create(profile_id=profile.pk, label="Bank")
            service = Service.objects.create(profile_id=profile.pk, counterparty_id=entity.pk, service_date=date.today())
            records = []
            for value in ("20.00", "30.00"):
                record = Record.objects.create(
                    profile_id=profile.pk, record_type="income", description="Receipt", category="Services",
                    total_amount=Decimal(value), payment_status="paid", bank_account_id=account.pk,
                    executed_at=now(), bank_reconciled_at=now(), calculation_source="service_receipt",
                )
                Receipt.objects.create(profile_id=profile.pk, service_id=service.pk, record_id=record.pk,
                                       bank_account_id=account.pk, request_key=uuid.uuid4())
                records.append(record)
            BankLine.objects.create(
                profile_id=profile.pk, bank_account_id=account.pk, transaction_date=date.today(),
                label="Matched", amount=Decimal("30.00"), status="matched", matched_record_id=records[1].pk,
                import_fingerprint="migration-matched",
            )
            executor = MigrationExecutor(connection)
            executor.migrate([("tracker", "0051_service_receipt_reconciliation")])
            new = executor.loader.project_state([("tracker", "0051_service_receipt_reconciliation")]).apps
            NewReceipt = new.get_model("tracker", "CompanyServiceReceipt")
            NewRecord = new.get_model("tracker", "CompanyFinancialRecord")
            migrated = list(NewReceipt.objects.order_by("pk"))
            self.assertEqual([r.amount for r in migrated], [Decimal("20.00"), Decimal("30.00")])
            self.assertTrue(all(r.created_record and r.record_id_snapshot == r.record_id for r in migrated))
            self.assertIsNone(NewRecord.objects.get(pk=records[0].pk).bank_reconciled_at)
            self.assertIsNotNone(NewRecord.objects.get(pk=records[1].pk).bank_reconciled_at)
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
