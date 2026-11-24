import json
import uuid
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from tracker.models import CompanyBankAccount, CompanyCounterparty, CompanyFinancialRecord, CompanyProfile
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
