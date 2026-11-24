import json
import uuid
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.test import TestCase
from django.urls import reverse

from tracker.models import (
    CompanyBankAccount, CompanyBankStatementLine, CompanyCounterparty, CompanyFinancialRecord,
    CompanyMembership, CompanyProfile, CompanyRecordAudit, CompanyServiceReceipt, Project, ProjectTax,
)
from tracker.views import execute_company_financial_record
from user.models import CustomUser


class CompanyServicesTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="service-user", password="password")
        self.client.force_login(self.user)
        self.profile = CompanyProfile.objects.create(owner=self.user, display_name="Practice")
        self.entity = CompanyCounterparty.objects.create(profile=self.profile, kind="customer", name="Hospital")
        self.account = CompanyBankAccount.objects.create(profile=self.profile, label="Bank", current_balance=Decimal("100.00"))

    def post_json(self, url, data):
        return self.client.post(url, data=json.dumps(data), content_type="application/json")

    def delete_json(self, url, data):
        return self.client.delete(url, data=json.dumps(data), content_type="application/json")

    def create_service(self, amounts):
        response = self.post_json(reverse("api:company_services"), {
            "counterparty": self.entity.pk, "service_date": "2025-01-03",
            "procedures": [{"description": f"Procedure {index}", "expected_amount": amount} for index, amount in enumerate(amounts)],
        })
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def receipt(self, service_id, amount, allocations=None, **extra):
        data = {
            "request_key": str(uuid.uuid4()), "amount": amount,
            "payment_date": date.today().isoformat(), "bank_account": self.account.pk,
            "allocations": allocations or [],
            **extra,
        }
        return self.post_json(reverse("api:company_service_receipt", args=[service_id]), data), data

    def test_partial_allocations_then_total_receipt(self):
        service = self.create_service(["100.00", "200.00"])
        ids = [p["id"] for p in service["procedures"]]
        response, data = self.receipt(service["id"], "90.00", [
            {"procedure": ids[0], "amount": "40.00"}, {"procedure": ids[1], "amount": "50.00"},
        ])
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["service"]["outstanding"], "210.00")
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("190.00"))
        record = CompanyFinancialRecord.objects.get(pk=response.json()["recordId"])
        self.assertEqual((record.record_type, record.payment_status, record.counterparty_id), ("income", "paid", self.entity.pk))
        self.assertIsNone(record.bank_reconciled_at)
        with transaction.atomic():
            self.assertEqual(execute_company_financial_record(record), Decimal("0.00"))
        repeat = self.post_json(reverse("api:company_service_receipt", args=[service["id"]]), data)
        self.assertEqual(repeat.status_code, 200)
        self.assertEqual(CompanyFinancialRecord.objects.count(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("190.00"))

        final, _ = self.receipt(service["id"], "210.00")
        self.assertEqual(final.status_code, 201, final.content)
        self.assertTrue(final.json()["service"]["closed"])
        self.assertEqual(final.json()["service"]["outstanding"], "0.00")
        self.assertEqual(final.json()["service"]["receipts"][-1]["allocations"], [])
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("400.00"))
        self.assertEqual(self.receipt(service["id"], "1.00")[0].status_code, 400)
        delete = self.client.delete(reverse("api:company_resource_detail", args=["records", record.pk]))
        self.assertEqual(delete.status_code, 409)
        bank_delete = self.client.delete(reverse("api:company_resource_detail", args=["bank-accounts", self.account.pk]))
        self.assertEqual(bank_delete.status_code, 409)
        bulk = self.post_json(reverse("api:company_resource_bulk", args=["records"]), {
            "item_ids": [record.pk], "bulk_payment_status": "cancelled",
        })
        self.assertEqual(bulk.status_code, 400, bulk.content)
        record.refresh_from_db()
        self.assertEqual(record.payment_status, "paid")
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("400.00"))

    def test_receipt_payload_keeps_payment_date_distinct_from_issue_date(self):
        service = self.create_service([None])
        receipt, _ = self.receipt(service["id"], "15.00", [
            {"procedure": service["procedures"][0]["id"], "amount": "15.00"},
        ])
        self.assertEqual(receipt.status_code, 201, receipt.content)
        row = receipt.json()["service"]["receipts"][0]
        self.assertEqual(row["paymentDate"], date.today().isoformat())
        CompanyFinancialRecord.objects.filter(pk=receipt.json()["recordId"]).update(
            payment_date=None, issue_date=date(2024, 2, 1),
        )
        row = self.client.get(reverse("api:company_services")).json()["services"][0]["receipts"][0]
        self.assertEqual(row["date"], "2024-02-01")
        self.assertIsNone(row["paymentDate"])
        self.assertEqual(row["allocations"][0]["amount"], "15.00")

    def test_receipt_allocation_can_be_corrected_after_settlement(self):
        service = self.create_service(["100.00", "200.00"])
        receipt, _ = self.receipt(service["id"], "300.00")
        self.assertEqual(receipt.status_code, 201, receipt.content)
        receipt_id = receipt.json()["service"]["receipts"][0]["id"]
        url = reverse("api:company_service_receipt_allocations", args=[service["id"], receipt_id])
        allocations = [
            {"procedure": service["procedures"][0]["id"], "amount": "100.00"},
            {"procedure": service["procedures"][1]["id"], "amount": "200.00"},
        ]
        result = self.client.patch(url, data=json.dumps({"allocations": allocations}), content_type="application/json")
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual([p["allocated"] for p in result.json()["procedures"]], ["100.00", "200.00"])
        self.assertEqual(CompanyFinancialRecord.objects.count(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("400.00"))

    def test_unknown_amounts_remain_open_and_can_be_set_later(self):
        service = self.create_service([None, "100.00"])
        response, _ = self.receipt(service["id"], "20.00", [
            {"procedure": service["procedures"][0]["id"], "amount": "20.00"},
        ])
        self.assertEqual(response.status_code, 201, response.content)
        self.assertIsNone(response.json()["service"]["outstanding"])
        self.assertFalse(response.json()["service"]["closed"])
        data = {
            "counterparty": self.entity.pk, "service_date": service["date"],
            "procedures": [
                {"id": p["id"], "description": p["description"], "expected_amount": amount}
                for p, amount in zip(service["procedures"], ["30.00", "100.00"])
            ],
        }
        result = self.client.patch(reverse("api:company_service_detail", args=[service["id"]]), data=json.dumps(data), content_type="application/json")
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()["outstanding"], "110.00")
        data["procedures"][0]["expected_amount"] = "10.00"
        result = self.client.patch(reverse("api:company_service_detail", args=[service["id"]]), data=json.dumps(data), content_type="application/json")
        self.assertEqual(result.status_code, 400)

    def test_unknown_total_can_be_explicitly_closed(self):
        service = self.create_service([None])
        response, _ = self.receipt(service["id"], "50.00", close=True)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()["service"]["closed"])
        self.assertIsNone(response.json()["service"]["outstanding"])
        reopened = self.post_json(reverse("api:company_service_reopen", args=[service["id"]]), {})
        self.assertFalse(reopened.json()["closed"])
        self.assertEqual(self.receipt(service["id"], "15.00")[0].status_code, 201)

    def test_zero_value_is_settled_but_can_be_reopened(self):
        service = self.create_service(["0.00"])
        self.assertTrue(service["closed"])
        result = self.post_json(reverse("api:company_service_reopen", args=[service["id"]]), {})
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json()["closed"])

    def test_validation_scoping_and_overpayment(self):
        service = self.create_service(["100.00"])
        other_user = CustomUser.objects.create_user(username="other", password="password")
        other_profile = CompanyProfile.objects.create(owner=other_user, display_name="Other")
        foreign_entity = CompanyCounterparty.objects.create(profile=other_profile, kind="customer", name="Other")
        foreign_account = CompanyBankAccount.objects.create(profile=other_profile, label="Other")
        bad_service = self.post_json(reverse("api:company_services"), {
            "counterparty": foreign_entity.pk, "service_date": "2025-01-01",
            "procedures": [{"description": "Work", "expected_amount": None}],
        })
        self.assertEqual(bad_service.status_code, 400)
        self.assertEqual(self.receipt(service["id"], "101.00")[0].status_code, 400)
        self.assertEqual(self.receipt(service["id"], "50.00", close=True)[0].status_code, 400)
        self.assertEqual(self.receipt(service["id"], "50.00", [{"procedure": service["procedures"][0]["id"], "amount": "40.00"}])[0].status_code, 400)
        self.assertEqual(self.receipt(service["id"], "50.00", bank_account=foreign_account.pk)[0].status_code, 400)
        self.client.force_login(other_user)
        self.assertEqual(self.receipt(service["id"], "50.00")[0].status_code, 404)
        self.assertEqual(CompanyFinancialRecord.objects.count(), 0)

    def test_existing_movement_is_shared_without_duplicate_income_or_balance_change(self):
        first = self.create_service(["30.00", "70.00"])
        second = self.create_service(["100.00"])
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Hospital receipt",
            counterparty=self.entity, category="Services", amount_without_vat=Decimal("200"),
            total_amount=Decimal("200"), payment_status="paid", payment_date=date.today(), bank_account=self.account,
        )
        allocations = [
            {"procedure": first["procedures"][0]["id"], "amount": "30.00"},
            {"procedure": first["procedures"][1]["id"], "amount": "70.00"},
        ]
        response, _ = self.receipt(first["id"], None, allocations, record_id=record.pk)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["service"]["received"], "100.00")
        response, _ = self.receipt(second["id"], "70.00", record_id=record.pk)
        self.assertEqual(response.status_code, 201, response.content)
        receipt_id = response.json()["service"]["receipts"][0]["id"]
        response, _ = self.receipt(second["id"], "31.00", record_id=record.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CompanyFinancialRecord.objects.count(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))
        detail = self.client.get(reverse("api:company_resource_detail", args=["records", record.pk])).json()
        self.assertEqual(len(detail["serviceReceipts"]), 2)

        url = reverse("api:company_service_receipt_allocations", args=[second["id"], receipt_id])
        changed = self.client.patch(url, data=json.dumps({"amount": "100.00", "allocations": []}), content_type="application/json")
        self.assertEqual(changed.status_code, 200, changed.content)
        self.assertTrue(changed.json()["closed"])
        invalid = self.client.patch(url, data=json.dumps({"amount": "101.00", "allocations": []}), content_type="application/json")
        self.assertEqual(invalid.status_code, 400)
        deleted = self.delete_json(reverse("api:company_service_detail", args=[first["id"]]), {"confirm": True})
        self.assertEqual(deleted.status_code, 204, deleted.content)
        self.assertTrue(CompanyFinancialRecord.objects.filter(pk=record.pk).exists())
        self.assertEqual(CompanyServiceReceipt.objects.filter(record=record, voided_at__isnull=True).count(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))

    def test_deleting_note_reverses_generated_movement_and_unmatches_bank_line(self):
        service = self.create_service(["80.00"])
        response, data = self.receipt(service["id"], "80.00")
        self.assertEqual(response.status_code, 201, response.content)
        record_id = response.json()["recordId"]
        line = CompanyBankStatementLine.objects.create(
            profile=self.profile, bank_account=self.account, transaction_date=date.today(),
            label="Hospital", amount=Decimal("80"), import_fingerprint="service-receipt-line",
        )
        matched = self.post_json(reverse("api:company_bank_reconciliation"), {
            "action": "match", "line_id": line.pk, "record_id": record_id,
        })
        self.assertEqual(matched.status_code, 200, matched.content)
        url = reverse("api:company_service_detail", args=[service["id"]])
        self.assertEqual(self.delete_json(url, {}).status_code, 400)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("180.00"))
        self.assertEqual(self.delete_json(url, {"confirm": True}).status_code, 204)
        self.account.refresh_from_db()
        line.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))
        self.assertEqual((line.status, line.matched_record_id, line.matched_at), ("unmatched", None, None))
        self.assertFalse(CompanyFinancialRecord.objects.filter(pk=record_id).exists())
        self.assertTrue(CompanyRecordAudit.objects.filter(record_id=record_id, action="deleted").exists())
        self.assertEqual(self.client.get(reverse("api:company_services")).json()["services"], [])
        self.assertEqual(self.post_json(reverse("api:company_service_receipt", args=[service["id"]]), data).status_code, 404)

    def test_deleting_note_preserves_generated_movement_shared_with_another_note(self):
        first = self.create_service([None])
        second = self.create_service([None])
        created, _ = self.receipt(first["id"], "100.00")
        record_id = created.json()["recordId"]
        receipt_id = created.json()["service"]["receipts"][0]["id"]
        changed = self.client.patch(
            reverse("api:company_service_receipt_allocations", args=[first["id"], receipt_id]),
            data=json.dumps({"amount": "75.00", "allocations": []}), content_type="application/json",
        )
        self.assertEqual(changed.status_code, 200, changed.content)
        shared, _ = self.receipt(second["id"], "25.00", record_id=record_id)
        self.assertEqual(shared.status_code, 201, shared.content)
        self.assertEqual(self.delete_json(reverse("api:company_service_detail", args=[first["id"]]), {"confirm": True}).status_code, 204)
        self.assertTrue(CompanyFinancialRecord.objects.filter(pk=record_id).exists())
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("200.00"))
        other = self.client.get(reverse("api:company_services")).json()["services"][0]
        self.assertEqual(other["received"], "25.00")

    def test_deleting_note_with_multiple_associations_cancels_its_unshared_movement_once(self):
        service = self.create_service([None])
        created, _ = self.receipt(service["id"], "100.00")
        record_id = created.json()["recordId"]
        receipt_id = created.json()["service"]["receipts"][0]["id"]
        changed = self.client.patch(
            reverse("api:company_service_receipt_allocations", args=[service["id"], receipt_id]),
            data=json.dumps({"amount": "75.00", "allocations": []}), content_type="application/json",
        )
        self.assertEqual(changed.status_code, 200, changed.content)
        linked, _ = self.receipt(service["id"], "25.00", record_id=record_id)
        self.assertEqual(linked.status_code, 201, linked.content)
        self.assertEqual(self.delete_json(reverse("api:company_service_detail", args=[service["id"]]), {"confirm": True}).status_code, 204)
        self.assertFalse(CompanyFinancialRecord.objects.filter(pk=record_id).exists())
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))

    def test_remove_receipt_reopens_service_and_prevents_replay(self):
        service = self.create_service(["50.00"])
        created, data = self.receipt(service["id"], "50.00")
        record_id = created.json()["recordId"]
        receipt_id = created.json()["service"]["receipts"][0]["id"]
        url = reverse("api:company_service_receipt_allocations", args=[service["id"], receipt_id])
        self.assertEqual(self.delete_json(url, {}).status_code, 400)
        self.assertEqual(self.delete_json(url, {"confirm": True}).status_code, 204)
        self.assertFalse(CompanyFinancialRecord.objects.filter(pk=record_id).exists())
        self.assertEqual(self.post_json(reverse("api:company_service_receipt", args=[service["id"]]), data).status_code, 409)
        current = self.client.get(reverse("api:company_services")).json()["services"][0]
        self.assertEqual(current["outstanding"], "50.00")
        self.assertFalse(current["closed"])
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))

    def test_edit_note_allows_removing_unallocated_procedures_and_editing_date(self):
        service = self.create_service(["100.00", None])
        created, _ = self.receipt(service["id"], "30.00", [
            {"procedure": service["procedures"][0]["id"], "amount": "30.00"},
        ])
        self.assertEqual(created.status_code, 201)
        url = reverse("api:company_service_detail", args=[service["id"]])
        data = {"counterparty": self.entity.pk, "service_date": "2025-01-04", "procedures": [
            {"id": service["procedures"][0]["id"], "description": "Updated", "expected_amount": "100.00"},
        ]}
        result = self.client.patch(url, data=json.dumps(data), content_type="application/json")
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual((result.json()["date"], len(result.json()["procedures"])), ("2025-01-04", 1))
        data["procedures"] = [{"description": "Other", "expected_amount": "100.00"}]
        result = self.client.patch(url, data=json.dumps(data), content_type="application/json")
        self.assertEqual(result.status_code, 400)

    def test_existing_movement_is_locked_while_associated(self):
        service = self.create_service([None])
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Receipt",
            counterparty=self.entity, category="Services", amount_without_vat=Decimal("100"),
            total_amount=Decimal("100"), payment_status="paid", payment_date=date.today(), bank_account=self.account,
        )
        linked, _ = self.receipt(service["id"], "50.00", record_id=record.pk)
        self.assertEqual(linked.status_code, 201)
        data = {
            "record_type": "income", "description": "Receipt", "issue_date": date.today().isoformat(),
            "payment_date": date.today().isoformat(), "counterparty": str(self.entity.pk),
            "category": "Services", "amount_without_vat": "80.00", "vat_rate": "0.00",
            "withholding_rate": "0.00", "payment_status": "paid", "accounting_status": "to_review",
            "service_kind": "other", "bank_account": str(self.account.pk),
        }
        detail = reverse("api:company_resource_detail", args=["records", record.pk])
        changed = self.client.patch(detail, data=json.dumps(data), content_type="application/json")
        self.assertEqual(changed.status_code, 400, changed.content)
        bulk = self.post_json(reverse("api:company_resource_bulk", args=["records"]), {
            "item_ids": [record.pk], "bulk_payment_status": "cancelled",
        })
        self.assertEqual(bulk.status_code, 400)
        self.assertEqual(self.client.delete(detail).status_code, 409)
        record.refresh_from_db()
        self.assertEqual(record.total_amount, Decimal("100.00"))

    def test_delete_is_atomic_when_a_generated_movement_has_project_taxes(self):
        service = self.create_service([None])
        first, _ = self.receipt(service["id"], "40.00")
        second, _ = self.receipt(service["id"], "60.00")
        project = Project.objects.create(company_profile=self.profile, name="Project")
        ProjectTax.objects.create(
            project=project, description="VAT", amount=Decimal("2.00"),
            source_company_record_id=second.json()["recordId"],
        )
        result = self.delete_json(reverse("api:company_service_detail", args=[service["id"]]), {"confirm": True})
        self.assertEqual(result.status_code, 409, result.content)
        self.assertEqual(CompanyFinancialRecord.objects.count(), 2)
        self.assertEqual(CompanyServiceReceipt.objects.filter(voided_at__isnull=True).count(), 2)
        self.assertTrue(CompanyFinancialRecord.objects.filter(pk=first.json()["recordId"]).exists())
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("200.00"))

    def test_members_without_record_permission_cannot_access_notes(self):
        service = self.create_service([None])
        viewer = CustomUser.objects.create_user(username="viewer", password="password")
        CompanyMembership.objects.create(profile=self.profile, user=viewer, can_manage_records=False)
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(reverse("api:company_services")).status_code, 404)
        self.assertEqual(self.delete_json(reverse("api:company_service_detail", args=[service["id"]]), {"confirm": True}).status_code, 404)
        dashboard = self.client.get(reverse("api:company_overview"))
        self.assertEqual(dashboard.status_code, 200, dashboard.content)
        self.assertIsNone(dashboard.json().get("serviceReceivables"))

    def test_dashboard_summarizes_known_and_unknown_notes_separately(self):
        known = self.create_service(["100.00"])
        self.create_service([None])
        settled = self.create_service(["20.00"])
        self.assertEqual(self.receipt(known["id"], "30.00")[0].status_code, 201)
        self.assertEqual(self.receipt(settled["id"], "20.00")[0].status_code, 201)
        dashboard = self.client.get(reverse("api:company_overview"))
        self.assertEqual(dashboard.status_code, 200, dashboard.content)
        self.assertEqual(dashboard.json()["serviceReceivables"], {
            "count": 2, "unknownCount": 1, "knownOutstanding": "70.00",
        })

    def test_existing_record_must_be_paid_and_with_matching_entity(self):
        service = self.create_service([None])
        other_entity = CompanyCounterparty.objects.create(profile=self.profile, kind="customer", name="Other")
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Receipt", counterparty=other_entity,
            category="Services", total_amount=Decimal("100"), payment_status="paid",
        )
        self.assertEqual(self.receipt(service["id"], "10.00", record_id=record.pk)[0].status_code, 400)
        record.counterparty = self.entity
        record.payment_status = "unpaid"
        record.save()
        self.assertEqual(self.receipt(service["id"], "10.00", record_id=record.pk)[0].status_code, 400)
