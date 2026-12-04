import json
import uuid
import tempfile
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.test import TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart
from django.urls import reverse

from tracker.models import (
    CompanyBankAccount, CompanyBankStatementLine, CompanyCounterparty, CompanyDocument, CompanyFinancialRecord,
    CompanyFiscalSettings, CompanyMembership, CompanyProfile, CompanyRecordAudit, CompanyServiceReceipt, Project, ProjectTax,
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

    def test_invoices_span_service_dates_and_separate_invoicing_from_payment(self):
        first = self.create_service(["20.00", "20.00", "20.00"])
        second = self.create_service(["20.00", "20.00", "20.00"])
        result = self.client.patch(reverse("api:company_service_detail", args=[second["id"]]), data=json.dumps({
            "counterparty": self.entity.pk, "service_date": "2025-03-03",
            "procedures": [{"id": p["id"], "description": p["description"], "expected_amount": p["expected"]} for p in second["procedures"]],
        }), content_type="application/json")
        self.assertEqual(result.status_code, 200, result.content)
        ids = [p["id"] for p in first["procedures"] + second["procedures"]]
        create_url = reverse("api:company_service_invoices")

        def invoice(procedures, withholding="0.00", vat="0.00"):
            result = self.post_json(create_url, {
                "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
                "issue_date": "2025-06-01", "reference": "FT 1",
                "withholding_amount": withholding, "vat_amount": vat,
                "items": [{"procedure": ids[index], "amount": "20.00"} for index in procedures],
            })
            self.assertEqual(result.status_code, 201, result.content)
            return result.json()

        first_invoice = invoice([1, 3, 5], "5.00", "10.00")
        self.assertEqual(first_invoice["total"], "70.00")
        self.assertEqual(first_invoice["net"], "65.00")
        self.assertEqual({item["date"] for item in first_invoice["items"]}, {"2025-01-03", "2025-03-03"})
        services = self.client.get(reverse("api:company_services")).json()["services"]
        self.assertTrue(all(not service["closed"] and service["received"] == "0.00" for service in services))
        self.assertEqual(sum(Decimal(p["invoicedPending"]) for service in services for p in service["procedures"]), Decimal("60.00"))
        conflict = self.post_json(create_url, {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk, "issue_date": "2025-06-01",
            "items": [{"procedure": ids[1], "amount": "1.00"}],
        })
        self.assertEqual(conflict.status_code, 400, conflict.content)
        self.assertEqual(self.receipt(first["id"], "20.00", [{"procedure": ids[1], "amount": "20.00"}])[0].status_code, 400)
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Hospital",
            counterparty=self.entity, category="Services", amount_without_vat=Decimal("60.00"),
            vat_amount=Decimal("10.00"), withholding_amount=Decimal("5.00"), total_amount=Decimal("65.00"),
            payment_status="paid", payment_date=date.today(), bank_account=self.account,
        )
        payment_url = reverse("api:company_service_invoice_payment", args=[first_invoice["id"]])
        record.vat_amount = Decimal("9.00")
        record.save(update_fields=["vat_amount"])
        self.assertEqual(self.post_json(payment_url, {"record_id": record.pk}).status_code, 400)
        record.vat_amount = Decimal("10.00")
        record.save(update_fields=["vat_amount"])
        self.assertEqual(self.post_json(payment_url, {"record_id": record.pk}).status_code, 200)
        services = self.client.get(reverse("api:company_services")).json()["services"]
        self.assertEqual(sum(Decimal(service["received"]) for service in services), Decimal("65.00"))
        self.assertEqual(sum(Decimal(service["outstanding"]) for service in services), Decimal("60.00"))
        self.assertEqual(sum(Decimal(p["allocated"]) for service in services for p in service["procedures"]), Decimal("60.00"))
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))
        self.assertEqual(self.post_json(payment_url, {"record_id": record.pk}).status_code, 409)
        bulk = self.post_json(reverse("api:company_resource_bulk", args=["records"]), {"item_ids": [record.pk], "bulk_payment_status": "cancelled"})
        self.assertEqual(bulk.status_code, 400)
        self.assertEqual(self.client.delete(reverse("api:company_resource_detail", args=["records", record.pk])).status_code, 409)

        second_invoice = invoice([0, 2])
        third_invoice = invoice([4])
        for invoice_row in (second_invoice, third_invoice):
            income = CompanyFinancialRecord.objects.create(
                profile=self.profile, record_type="income", description="Hospital",
                counterparty=self.entity, category="Services", amount_without_vat=invoice_row["total"],
                total_amount=invoice_row["net"], payment_status="paid", payment_date=date.today(),
                bank_account=self.account,
            )
            result = self.post_json(reverse("api:company_service_invoice_payment", args=[invoice_row["id"]]), {"record_id": income.pk})
            self.assertEqual(result.status_code, 200, result.content)
        services = self.client.get(reverse("api:company_services")).json()["services"]
        self.assertTrue(all(service["closed"] and service["outstanding"] == "0.00" for service in services))
        self.assertEqual(self.delete_json(payment_url, {"confirm": True}).status_code, 200)
        services = self.client.get(reverse("api:company_services")).json()["services"]
        self.assertTrue(all(not service["closed"] for service in services))
        self.assertTrue(CompanyFinancialRecord.objects.filter(pk=record.pk).exists())
        self.assertEqual(self.delete_json(reverse("api:company_service_invoice_detail", args=[first_invoice["id"]]), {"confirm": True}).status_code, 204)

    def test_invoice_documents_patient_reference_and_company_isolation(self):
        created = self.post_json(reverse("api:company_services"), {
            "counterparty": self.entity.pk, "service_date": "2025-01-03",
            "procedures": [{"description": "Surgery", "patient_reference": "D-42", "expected_amount": None}],
        })
        self.assertEqual(created.status_code, 201, created.content)
        procedure = created.json()["procedures"][0]
        self.assertEqual(procedure["patientReference"], "D-42")
        document = CompanyDocument.objects.create(
            profile=self.profile, uploaded_by=self.user, title="Invoice", document_type="issued_invoice",
            counterparty=self.entity, issue_date="2025-06-01", source_url="https://example.com/invoice.pdf",
        )
        invoice_data = {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk, "issue_date": "2025-06-01",
            "document_id": document.pk,
            "items": [{"procedure": procedure["id"], "amount": "100.00"}],
        }
        result = self.post_json(reverse("api:company_service_invoices"), invoice_data)
        self.assertEqual(result.status_code, 201, result.content)
        self.assertEqual(result.json()["items"][0]["patientReference"], "D-42")
        self.assertEqual(result.json()["documentId"], document.pk)
        retry = self.post_json(reverse("api:company_service_invoices"), invoice_data)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json()["id"], result.json()["id"])
        document_url = reverse("api:company_service_invoice_detail", args=[result.json()["id"]])
        response = self.client.delete(reverse("api:company_resource_detail", args=["documents", document.pk]))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.patch(document_url, data=json.dumps({"document_id": None}), content_type="application/json").json()["documentId"], None)
        retry = self.post_json(reverse("api:company_service_invoices"), invoice_data)
        self.assertEqual(retry.status_code, 409)
        other_user = CustomUser.objects.create_user(username="invoice-other", password="password")
        CompanyProfile.objects.create(owner=other_user, display_name="Other")
        self.client.force_login(other_user)
        self.assertEqual(self.post_json(reverse("api:company_service_invoice_payment", args=[result.json()["id"]]), {"record_id": 1}).status_code, 404)

    def test_unknown_amount_invoice_settles_only_after_dated_payment(self):
        service = self.create_service([None])
        result = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk, "issue_date": "2025-06-01",
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        })
        self.assertEqual(result.status_code, 201, result.content)
        payment_url = reverse("api:company_service_invoice_payment", args=[result.json()["id"]])
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Hospital",
            counterparty=self.entity, category="Services", amount_without_vat=Decimal("100.00"),
            total_amount=Decimal("100.00"), payment_status="paid",
        )
        self.assertEqual(self.post_json(payment_url, {"record_id": record.pk}).status_code, 400)
        record.payment_date = date.today()
        record.save(update_fields=["payment_date"])
        self.assertEqual(self.post_json(payment_url, {"record_id": record.pk}).status_code, 200)
        self.assertTrue(self.profile.services.get(pk=service["id"]).closed)
        self.assertEqual(self.delete_json(payment_url, {"confirm": True}).status_code, 200)
        self.assertFalse(self.profile.services.get(pk=service["id"]).closed)
        self.assertEqual(self.delete_json(reverse("api:company_service_invoice_detail", args=[result.json()["id"]]), {"confirm": True}).status_code, 204)

    def test_create_invoice_receipt_uses_net_and_updates_balance_once(self):
        CompanyFiscalSettings.objects.create(profile=self.profile)
        service = self.create_service(["100.00"])
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk, "issue_date": "2025-06-01",
            "vat_amount": "23.00", "withholding_amount": "11.50",
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        }).json()
        url = reverse("api:company_service_invoice_payment", args=[invoice["id"]])
        data = {"bank_account": self.account.pk, "payment_date": date.today().isoformat(), "service_kind": "operational"}
        self.assertEqual(self.post_json(url, {**data, "payment_date": (date.today() + timedelta(days=1)).isoformat()}).status_code, 400)
        self.assertEqual(self.post_json(url, {**data, "service_kind": "medical_act"}).status_code, 400)
        self.assertFalse(CompanyFinancialRecord.objects.exists())
        response = self.post_json(url, data)
        self.assertEqual(response.status_code, 200, response.content)
        record = CompanyFinancialRecord.objects.get(pk=response.json()["recordId"])
        self.assertEqual((record.vat_amount, record.withholding_amount, record.total_amount), (Decimal("23.00"), Decimal("11.50"), Decimal("111.50")))
        self.assertEqual(record.payment_date, date.today())
        self.assertEqual(record.fiscal_breakdown["withholdingAmount"], "11.50")
        self.assertTrue(self.profile.services.get(pk=service["id"]).closed)
        self.assertEqual(self.post_json(url, data).status_code, 409)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("211.50"))
        self.assertEqual(self.delete_json(url, {"confirm": True}).status_code, 200)
        self.assertEqual(self.client.delete(reverse("api:company_resource_detail", args=["records", record.pk])).status_code, 204)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))

    def test_scanned_document_only_preserves_invoice_details_for_receipt(self):
        self.profile.nipc = "123456789"
        self.profile.save(update_fields=["nipc"])
        self.entity.nif = "987654321"
        self.entity.save(update_fields=["nif"])
        scan = self.client.post(reverse("api:company_receipt_scan"), {
            "creation_mode": "document_only", "invoice_direction": "issued",
            "qr_payload": "A:123456789*B:987654321*F:20250103*G:FT 1/1*I7:100.00*N:23.00*O:123.00*P:11.50",
            "source_url": "https://example.com/invoice.pdf",
        })
        self.assertEqual(scan.status_code, 201, scan.content)
        document_id = scan.json()["document"]["id"]
        self.assertIsNone(scan.json()["record"])
        self.assertEqual(scan.json()["nextUrl"], f"/tracker/company/documents/{document_id}/")
        self.assertFalse(self.profile.financial_records.exists())
        self.assertFalse(CompanyFiscalSettings.objects.filter(profile=self.profile).exists())
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))

        service = self.create_service(["100.00"])
        data = {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "reference": "FT 1/1", "document_id": document_id,
            "vat_amount": "23.00", "withholding_amount": "11.50",
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        }
        mismatch = self.post_json(reverse("api:company_service_invoices"), {**data, "vat_amount": "0.00"})
        self.assertEqual(mismatch.status_code, 400, mismatch.content)
        mismatch = self.post_json(reverse("api:company_service_invoices"), {**data, "issue_date": "2025-01-04"})
        self.assertEqual(mismatch.status_code, 400, mismatch.content)
        response = self.post_json(reverse("api:company_service_invoices"), data)
        self.assertEqual(response.status_code, 201, response.content)
        CompanyFiscalSettings.objects.create(
            profile=self.profile, service_kind_options=[{"code": "operational", "label": "Operacional"}],
        )
        payment = self.post_json(reverse("api:company_service_invoice_payment", args=[response.json()["id"]]), {
            "payment_date": date.today().isoformat(), "bank_account": self.account.pk,
        })
        self.assertEqual(payment.status_code, 200, payment.content)
        record = self.profile.financial_records.get(pk=payment.json()["recordId"])
        self.assertEqual((record.document_id, record.invoice_number, record.series), (document_id, "FT 1/1", "FT 1"))
        self.assertEqual((record.amount_without_vat, record.vat_amount, record.withholding_amount, record.total_amount),
                         (Decimal("100.00"), Decimal("23.00"), Decimal("11.50"), Decimal("111.50")))
        self.assertEqual((record.service_kind, record.counterparty_tax_id), ("other", "987654321"))
        self.assertEqual(self.delete_json(reverse("api:company_service_invoice_payment", args=[response.json()["id"]]), {"confirm": True}).status_code, 409)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("211.50"))

    def test_scanning_only_a_document_does_not_create_an_entity_or_financial_effects(self):
        response = self.client.post(reverse("api:company_receipt_scan"), {
            "creation_mode": "document_only",
            "qr_payload": "A:123456789*F:20250103*G:FT 1/2*I7:100.00*N:23.00*O:123.00",
            "source_url": "https://example.com/received.pdf",
        })
        self.assertEqual(response.status_code, 201, response.content)
        document = self.profile.documents.get(pk=response.json()["document"]["id"])
        self.assertEqual((document.document_type, document.extracted_base_amount, document.extracted_vat_amount),
                         ("received_invoice", Decimal("100.00"), Decimal("23.00")))
        self.assertIsNone(document.counterparty_id)
        self.assertEqual(self.profile.counterparties.count(), 1)
        self.assertFalse(self.profile.financial_records.exists())
        self.assertFalse(CompanyFiscalSettings.objects.filter(profile=self.profile).exists())
        self.assertEqual(self.client.post(reverse("api:company_receipt_scan"), {
            "creation_mode": "invalid",
        }).status_code, 400)
        self.assertEqual(self.profile.documents.count(), 1)

    def test_create_invoice_receipt_without_withholding_and_with_unconfigured_tax(self):
        service = self.create_service(["100.00", "100.00", "100.00"])
        def create_invoice(index, vat):
            return self.post_json(reverse("api:company_service_invoices"), {
                "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk, "issue_date": "2025-06-01",
                "vat_amount": vat, "items": [{"procedure": service["procedures"][index]["id"], "amount": "100.00"}],
            }).json()
        invalid = create_invoice(0, "9.00")
        valid = create_invoice(1, "0.00")
        data = {"bank_account": self.account.pk, "payment_date": date.today().isoformat(), "service_kind": "medical_act"}
        self.assertEqual(self.post_json(reverse("api:company_service_invoice_payment", args=[invalid["id"]]), data).status_code, 400)
        response = self.post_json(reverse("api:company_service_invoice_payment", args=[valid["id"]]), data)
        self.assertEqual(response.status_code, 200, response.content)
        record = CompanyFinancialRecord.objects.get(pk=response.json()["recordId"])
        self.assertEqual((record.vat_amount, record.withholding_amount, record.total_amount), (Decimal("0.00"), Decimal("0.00"), Decimal("100.00")))
        independent = create_invoice(2, "0.00")
        response = self.post_json(reverse("api:company_service_invoice_payment", args=[independent["id"]]), {**data, "service_kind": "independent_service"})
        self.assertEqual(response.status_code, 200, response.content)
        record = CompanyFinancialRecord.objects.get(pk=response.json()["recordId"])
        self.assertEqual(record.fiscal_breakdown["withholdingAmount"], "0.00")
        self.assertEqual(record.fiscal_breakdown["cashAmount"], "100.00")

    def test_invoice_attachments_require_document_permission(self):
        service = self.create_service([None])
        member = CustomUser.objects.create_user(username="records-only", password="password")
        CompanyMembership.objects.create(profile=self.profile, user=member, can_manage_records=True, can_manage_documents=False)
        self.client.force_login(member)
        data = {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk, "issue_date": "2025-06-01",
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        }
        url = reverse("api:company_service_invoices")
        document = CompanyDocument.objects.create(
            profile=self.profile, uploaded_by=self.user, title="Invoice", document_type="issued_invoice",
            counterparty=self.entity, issue_date="2025-06-01", source_url="https://example.com/invoice.pdf",
        )
        self.assertEqual(self.post_json(url, {**data, "document_id": document.pk}).status_code, 403)
        result = self.post_json(url, data)
        self.assertEqual(result.status_code, 201, result.content)
        detail = reverse("api:company_service_invoice_detail", args=[result.json()["id"]])
        self.assertEqual(self.client.patch(detail, data=json.dumps({"document_id": document.pk}), content_type="application/json").status_code, 403)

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

    def test_dashboard_distinguishes_unbilled_services_and_unpaid_invoices(self):
        invoiced = self.create_service(["676.00"])
        unbilled = self.create_service(["100.00"])
        unknown = self.create_service([None])
        self.assertEqual(self.receipt(unbilled["id"], "30.00")[0].status_code, 201)
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "reference": "333", "vat_amount": "155.48",
            "withholding_amount": "0.00",
            "items": [{"procedure": invoiced["procedures"][0]["id"], "amount": "676.00"}],
        })
        self.assertEqual(invoice.status_code, 201, invoice.content)

        dashboard = self.client.get(reverse("api:company_overview"), {"summary": "1"})
        self.assertEqual(dashboard.status_code, 200, dashboard.content)
        actions = dashboard.json()["serviceActions"]
        self.assertEqual({row["id"] for row in actions["unbilled"]}, {unbilled["id"], unknown["id"]})
        known_row = next(row for row in actions["unbilled"] if row["id"] == unbilled["id"])
        self.assertEqual(known_row["knownAmount"], "70.00")
        self.assertFalse(known_row["unknown"])
        self.assertTrue(next(row for row in actions["unbilled"] if row["id"] == unknown["id"])["unknown"])
        self.assertEqual(len(actions["invoices"]), 1)
        self.assertEqual(actions["invoices"][0]["reference"], "333")
        self.assertEqual(actions["invoices"][0]["net"], "831.48")

    def test_pending_receipts_do_not_duplicate_unpaid_service_invoices(self):
        service = self.create_service(["100.00"])
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "reference": "444", "vat_amount": "23.00",
            "withholding_amount": "0.00",
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        })
        self.assertEqual(invoice.status_code, 201, invoice.content)
        document = CompanyDocument.objects.create(
            profile=self.profile, uploaded_by=self.user, title="Invoice 444", document_type="issued_invoice",
            counterparty=self.entity, issue_date="2025-01-03", source_url="https://example.com/444.pdf",
        )
        common = dict(
            profile=self.profile, record_type="income", counterparty=self.entity, category="Services",
            payment_status="unpaid",
        )
        same = CompanyFinancialRecord.objects.create(
            description="Same receivable", issue_date="2025-01-03", amount_without_vat=Decimal("100.00"),
            vat_amount=Decimal("23.00"), total_amount=Decimal("123.00"), document=document, **common,
        )
        attached = self.client.patch(
            reverse("api:company_service_invoice_detail", args=[invoice.json()["id"]]),
            data=json.dumps({"document_id": document.pk}), content_type="application/json",
        )
        self.assertEqual(attached.json()["recordId"], same.pk)
        other = CompanyFinancialRecord.objects.create(
            description="Other receivable", issue_date="2025-02-10", amount_without_vat=Decimal("50.00"),
            vat_amount=Decimal("0.00"), total_amount=Decimal("50.00"), **common,
        )
        summary = self.client.get(reverse("api:company_overview"), {"summary": "1"}).json()
        self.assertEqual(len(summary["serviceActions"]["invoices"]), 1)
        self.assertEqual([row["id"] for row in summary["pendingIncomeRecords"]], [other.pk])

        payment = self.post_json(reverse("api:company_service_invoice_payment", args=[invoice.json()["id"]]), {
            "bank_account": self.account.pk, "payment_date": date.today().isoformat(),
            "partial_payment": True, "settlement_amount": "50.00",
        })
        self.assertEqual(payment.status_code, 200, payment.content)
        self.assertEqual((payment.json()["paymentStatus"], payment.json()["received"], payment.json()["remaining"]), ("partial", "50.00", "73.00"))
        same.refresh_from_db()
        self.assertEqual(same.payment_status, "partial")
        self.assertFalse(self.profile.services.get(pk=service["id"]).closed)
        row = self.client.get(reverse("api:company_services")).json()["services"][0]
        self.assertEqual((row["received"], row["outstanding"]), ("50.00", "59.35"))
        self.assertEqual((row["procedures"][0]["allocated"], row["procedures"][0]["invoicedPending"]), ("40.65", "59.35"))
        summary = self.client.get(reverse("api:company_overview"), {"summary": "1"}).json()
        self.assertEqual(summary["serviceReceivables"]["knownOutstanding"], "59.35")
        self.assertEqual(summary["serviceActions"]["invoices"][0]["remaining"], "73.00")
        payment = self.post_json(reverse("api:company_service_invoice_payment", args=[invoice.json()["id"]]), {
            "bank_account": self.account.pk, "payment_date": date.today().isoformat(),
        })
        self.assertEqual(payment.status_code, 200, payment.content)
        self.assertEqual(payment.json()["paymentStatus"], "paid")
        same.refresh_from_db()
        self.assertEqual(same.payment_status, "paid")
        self.assertTrue(self.profile.services.get(pk=service["id"]).closed)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("223.00"))

    def test_receipt_reuses_record_created_after_document_attachment(self):
        service = self.create_service(["100.00"])
        document = CompanyDocument.objects.create(
            profile=self.profile, title="Invoice", document_type="issued_invoice",
            source_url="https://example.com/invoice.pdf",
        )
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "vat_amount": "23.00", "document_id": document.pk,
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        }).json()
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Invoice",
            counterparty=self.entity, category="Services", document=document,
            amount_without_vat=Decimal("100.00"), vat_amount=Decimal("23.00"),
            total_amount=Decimal("123.00"), payment_status="unpaid",
        )
        url = reverse("api:company_service_invoice_payment", args=[invoice["id"]])
        response = self.post_json(url, {
            "bank_account": self.account.pk, "payment_date": date.today().isoformat(),
            "partial_payment": True, "settlement_amount": "23.00",
        })
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["recordId"], record.pk)
        record.refresh_from_db()
        self.assertEqual(record.payment_status, "partial")
        self.assertEqual(CompanyFinancialRecord.objects.filter(settlement_parent__isnull=True).count(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("123.00"))

    def test_paying_document_record_updates_service_and_invoice(self):
        service = self.create_service(["100.00"])
        document = CompanyDocument.objects.create(
            profile=self.profile, title="Invoice", document_type="issued_invoice",
            source_url="https://example.com/invoice.pdf",
        )
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "document_id": document.pk,
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        }).json()
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Invoice",
            counterparty=self.entity, category="Services", document=document,
            amount_without_vat=Decimal("100.00"), total_amount=Decimal("100.00"), payment_status="unpaid",
        )
        url = reverse("api:company_income_payment", args=[record.pk])
        payment = {"bank_account": self.account.pk, "payment_date": date.today().isoformat()}
        response = self.post_json(url, {**payment, "partial_payment": True, "settlement_amount": "40.00"})
        self.assertEqual(response.status_code, 200, response.content)
        payload = self.client.get(reverse("api:company_services")).json()
        self.assertEqual((payload["invoices"][0]["paymentStatus"], payload["invoices"][0]["remaining"]), ("partial", "60.00"))
        self.assertEqual((payload["services"][0]["received"], payload["services"][0]["outstanding"]), ("40.00", "60.00"))
        response = self.post_json(url, payment)
        self.assertEqual(response.status_code, 200, response.content)
        payload = self.client.get(reverse("api:company_services")).json()
        self.assertEqual((payload["invoices"][0]["paymentStatus"], payload["services"][0]["closed"]), ("paid", True))
        self.assertEqual(payload["invoices"][0]["recordId"], record.pk)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("200.00"))

    def test_legacy_partial_invoice_requires_known_outstanding_before_payment(self):
        service = self.create_service(["100.00"])
        document = CompanyDocument.objects.create(
            profile=self.profile, title="Invoice", document_type="issued_invoice",
            source_url="https://example.com/invoice.pdf",
        )
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Invoice",
            counterparty=self.entity, category="Services", document=document,
            amount_without_vat=Decimal("100.00"), total_amount=Decimal("100.00"), payment_status="partial",
        )
        response = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "document_id": document.pk,
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        })
        self.assertEqual(response.status_code, 201, response.content)
        invoice = response.json()
        self.assertEqual(invoice["recordId"], record.pk)
        self.assertIsNone(invoice["remaining"])
        self.assertTrue(invoice["needsRemainingBeforePayment"])
        row = self.client.get(reverse("api:company_services")).json()["services"][0]
        self.assertIsNone(row["received"])
        self.assertIsNone(row["outstanding"])
        summary = self.client.get(reverse("api:company_overview"), {"summary": "1"}).json()
        self.assertEqual(summary["serviceReceivables"]["unknownCount"], 1)
        payment = {"bank_account": self.account.pk, "payment_date": date.today().isoformat()}
        url = reverse("api:company_service_invoice_payment", args=[invoice["id"]])
        self.assertEqual(self.post_json(url, payment).status_code, 400)
        response = self.post_json(url, {**payment, "remaining_before_payment": "60.00"})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["paymentStatus"], "paid")
        self.assertTrue(self.profile.services.get(pk=service["id"]).closed)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("160.00"))

    def test_conflicting_document_record_is_not_paid_or_duplicated(self):
        service = self.create_service(["100.00"])
        document = CompanyDocument.objects.create(
            profile=self.profile, title="Invoice", document_type="issued_invoice",
            source_url="https://example.com/invoice.pdf",
        )
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "document_id": document.pk,
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        }).json()
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Different invoice",
            counterparty=self.entity, category="Services", document=document,
            amount_without_vat=Decimal("90.00"), total_amount=Decimal("90.00"), payment_status="unpaid",
        )
        payment = {"bank_account": self.account.pk, "payment_date": date.today().isoformat()}
        self.assertEqual(self.post_json(reverse("api:company_service_invoice_payment", args=[invoice["id"]]), payment).status_code, 409)
        self.assertEqual(self.post_json(reverse("api:company_income_payment", args=[record.pk]), payment).status_code, 409)
        record.refresh_from_db()
        self.assertEqual(record.payment_status, "unpaid")
        self.assertEqual(CompanyFinancialRecord.objects.count(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))

    def test_total_invoice_below_service_value_does_not_close_service(self):
        service = self.create_service(["100.00"])
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "billing_mode": "total", "base_amount": "60.00",
            "items": [{"procedure": service["procedures"][0]["id"], "amount": None}],
        }).json()
        response = self.post_json(reverse("api:company_service_invoice_payment", args=[invoice["id"]]), {
            "bank_account": self.account.pk, "payment_date": date.today().isoformat(),
        })
        self.assertEqual(response.status_code, 200, response.content)
        row = self.client.get(reverse("api:company_services")).json()["services"][0]
        self.assertEqual((row["closed"], row["received"], row["outstanding"]), (False, "60.00", "40.00"))
        self.assertEqual((row["procedures"][0]["allocated"], row["procedures"][0]["invoicedPending"]), ("60.00", "0.00"))
        summary = self.client.get(reverse("api:company_overview"), {"summary": "1"}).json()
        self.assertEqual(summary["serviceActions"]["unbilled"][0]["knownAmount"], "40.00")
        self.assertEqual(self.receipt(service["id"], "41.00")[0].status_code, 400)
        final, _ = self.receipt(service["id"], "40.00", [
            {"procedure": service["procedures"][0]["id"], "amount": "40.00"},
        ])
        self.assertEqual(final.status_code, 201, final.content)
        self.assertTrue(final.json()["service"]["closed"])

    def test_partial_invoice_across_services_allocates_net_and_base_without_duplication(self):
        first = self.create_service(["30.00"])
        second = self.create_service(["70.00"])
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "vat_amount": "23.00",
            "items": [
                {"procedure": first["procedures"][0]["id"], "amount": "30.00"},
                {"procedure": second["procedures"][0]["id"], "amount": "70.00"},
            ],
        }).json()
        url = reverse("api:company_service_invoice_payment", args=[invoice["id"]])
        payment = {"bank_account": self.account.pk, "payment_date": date.today().isoformat()}
        response = self.post_json(url, {**payment, "partial_payment": True, "settlement_amount": "61.50"})
        self.assertEqual(response.status_code, 200, response.content)
        payload = self.client.get(reverse("api:company_services")).json()
        rows = {row["id"]: row for row in payload["services"]}
        self.assertEqual((rows[first["id"]]["received"], rows[first["id"]]["outstanding"]), ("18.45", "15.00"))
        self.assertEqual((rows[second["id"]]["received"], rows[second["id"]]["outstanding"]), ("43.05", "35.00"))
        self.assertEqual(self.post_json(url, payment).status_code, 200)
        payload = self.client.get(reverse("api:company_services")).json()
        self.assertTrue(all(row["closed"] for row in payload["services"]))
        for row in payload["services"]:
            self.assertEqual(len(row["invoiceReceipts"]), 2)
            self.assertEqual(sum(Decimal(r["allocations"][0]["amount"]) for r in row["invoiceReceipts"]), Decimal(row["received"]))
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("223.00"))

    def test_small_installments_never_reverse_procedure_allocations(self):
        service = self.create_service(["0.01", "0.01", "0.01"])
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03",
            "items": [{"procedure": p["id"], "amount": "0.01"} for p in service["procedures"]],
        }).json()
        url = reverse("api:company_service_invoice_payment", args=[invoice["id"]])
        payment = {"bank_account": self.account.pk, "payment_date": date.today().isoformat()}
        for _ in range(2):
            response = self.post_json(url, {**payment, "partial_payment": True, "settlement_amount": "0.01"})
            self.assertEqual(response.status_code, 200, response.content)
        row = self.client.get(reverse("api:company_services")).json()["services"][0]
        self.assertEqual(row["received"], "0.02")
        for receipt in row["invoiceReceipts"]:
            self.assertTrue(all(Decimal(a["amount"]) >= 0 for a in receipt["allocations"]))
        self.assertEqual(self.post_json(url, payment).status_code, 200)
        row = self.client.get(reverse("api:company_services")).json()["services"][0]
        self.assertEqual([p["allocated"] for p in row["procedures"]], ["0.01", "0.01", "0.01"])
        self.assertEqual(sum(Decimal(a["amount"]) for r in row["invoiceReceipts"] for a in r["allocations"]), Decimal("0.03"))

    def test_ambiguous_document_records_do_not_create_another_receipt(self):
        service = self.create_service(["100.00"])
        document = CompanyDocument.objects.create(
            profile=self.profile, title="Invoice", document_type="issued_invoice",
            source_url="https://example.com/invoice.pdf",
        )
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "document_id": document.pk,
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        }).json()
        for _ in range(2):
            CompanyFinancialRecord.objects.create(
                profile=self.profile, record_type="income", description="Invoice",
                counterparty=self.entity, category="Services", document=document,
                amount_without_vat=Decimal("100.00"), total_amount=Decimal("100.00"), payment_status="unpaid",
            )
        response = self.post_json(reverse("api:company_service_invoice_payment", args=[invoice["id"]]), {
            "bank_account": self.account.pk, "payment_date": date.today().isoformat(),
        })
        self.assertEqual(response.status_code, 409)
        self.assertEqual(CompanyFinancialRecord.objects.count(), 2)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))

    def test_reconcile_duplicate_preserves_document_invoice_and_audit(self):
        service = self.create_service(["100.00"])
        document = CompanyDocument.objects.create(
            profile=self.profile, title="Invoice", document_type="issued_invoice",
            source_url="https://example.com/invoice.pdf",
        )
        duplicate = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Scanned invoice",
            counterparty=self.entity, category="Services", document=document,
            amount_without_vat=Decimal("100.00"), total_amount=Decimal("100.00"),
            payment_status="unpaid", issue_date=date(2025, 1, 3), notes="Original notes",
        )
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "document_id": document.pk,
            "items": [{"procedure": service["procedures"][0]["id"], "amount": "100.00"}],
        }).json()
        self.assertEqual(invoice["recordId"], duplicate.pk)
        primary = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Service payment",
            counterparty=self.entity, category="Services", issue_date=date(2025, 1, 3),
            amount_without_vat=Decimal("100.00"), total_amount=Decimal("100.00"),
            payment_status="paid", payment_date=date.today(), bank_account=self.account,
        )
        url = reverse("api:company_record_reconcile_duplicate", args=[primary.pk])
        preview = self.post_json(url, {"duplicate_id": duplicate.pk})
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertEqual(preview.json()["duplicate"]["notes"], "Original notes")
        self.assertEqual(self.post_json(url, {"duplicate_id": duplicate.pk, "confirm": True}).status_code, 400)
        result = self.post_json(url, {"duplicate_id": duplicate.pk, "confirm": True, "preview_token": preview.json()["previewToken"]})
        self.assertEqual(result.status_code, 200, result.content)
        primary.refresh_from_db()
        duplicate.refresh_from_db()
        self.assertEqual(primary.document_id, document.pk)
        self.assertEqual((duplicate.merged_into_id, duplicate.payment_status, duplicate.merged_original_payment_status),
                         (primary.pk, "cancelled", "unpaid"))
        self.assertEqual(duplicate.notes, "Original notes")
        self.assertEqual(duplicate.merged_by, self.user)
        details = self.client.get(reverse("api:company_resource_detail", args=["records", duplicate.pk])).json()
        self.assertEqual(details["mergedIntoUrl"], f"/tracker/company/records/{primary.pk}/")
        self.assertEqual(details["mergeAudit"]["originalStatus"], "unpaid")
        primary_details = self.client.get(reverse("api:company_resource_detail", args=["records", primary.pk])).json()
        self.assertEqual(primary_details["mergedRecords"][0]["id"], duplicate.pk)
        self.assertEqual(next(field["value"] for field in primary_details["fields"] if field["name"] == "record_type"), "income")
        payload = self.client.get(reverse("api:company_services")).json()
        self.assertEqual(payload["invoices"][0]["recordId"], primary.pk)
        self.assertEqual(payload["invoices"][0]["paymentStatus"], "paid")
        self.assertTrue(payload["services"][0]["closed"])
        self.assertEqual(self.client.delete(reverse("api:company_resource_detail", args=["records", duplicate.pk])).status_code, 409)
        bulk = self.post_json(reverse("api:company_resource_bulk", args=["records"]), {
            "item_ids": [duplicate.pk], "bulk_payment_status": "paid",
        })
        self.assertEqual(bulk.status_code, 400, bulk.content)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("100.00"))

    def test_reconcile_paid_duplicates_requires_review_and_reverses_one_balance(self):
        records = [CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description=f"Payment {index}",
            counterparty=self.entity, category="Services", issue_date=date(2025, 1, 3),
            amount_without_vat=Decimal("100.00"), total_amount=Decimal("100.00"), payment_status="unpaid",
        ) for index in range(2)]
        for record in records:
            response = self.post_json(reverse("api:company_income_payment", args=[record.pk]), {
                "payment_date": date.today().isoformat(), "bank_account": self.account.pk,
            })
            self.assertEqual(response.status_code, 200, response.content)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("300.00"))
        url = reverse("api:company_record_reconcile_duplicate", args=[records[0].pk])
        preview = self.post_json(url, {"duplicate_id": records[1].pk}).json()
        self.assertEqual(preview["balanceToReverse"], "100.00")
        data = {"duplicate_id": records[1].pk, "confirm": True, "preview_token": preview["previewToken"]}
        self.assertEqual(self.post_json(url, data).status_code, 400)
        self.assertEqual(self.post_json(url, {**data, "same_payment": True}).status_code, 200)
        self.assertEqual(self.post_json(url, {**data, "same_payment": True}).status_code, 400)
        records[1].refresh_from_db()
        self.assertEqual(records[1].merged_reversed_balance_amount, Decimal("100.00"))
        self.assertEqual(records[1].merged_reversed_balance_account_id, self.account.pk)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("200.00"))

    def test_reconcile_rejects_mismatches_and_stale_review(self):
        primary = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Payment",
            counterparty=self.entity, category="Services", issue_date=date(2025, 1, 3),
            amount_without_vat=Decimal("100.00"), total_amount=Decimal("100.00"), payment_status="unpaid",
        )
        duplicate = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Invoice",
            counterparty=self.entity, category="Services", issue_date=date(2025, 1, 3),
            amount_without_vat=Decimal("90.00"), total_amount=Decimal("90.00"), payment_status="unpaid",
        )
        url = reverse("api:company_record_reconcile_duplicate", args=[primary.pk])
        self.assertEqual(self.post_json(url, {"duplicate_id": duplicate.pk}).status_code, 400)
        duplicate.amount_without_vat = duplicate.total_amount = Decimal("100.00")
        duplicate.save()
        preview = self.post_json(url, {"duplicate_id": duplicate.pk}).json()
        duplicate.notes = "Changed after review"
        duplicate.save()
        response = self.post_json(url, {"duplicate_id": duplicate.pk, "confirm": True, "preview_token": preview["previewToken"]})
        self.assertEqual(response.status_code, 400)
        duplicate.refresh_from_db()
        self.assertIsNone(duplicate.merged_into_id)

    def test_reconcile_blocks_duplicate_with_partial_payments(self):
        primary = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Primary",
            counterparty=self.entity, category="Services", issue_date=date(2025, 1, 3),
            amount_without_vat=Decimal("100.00"), total_amount=Decimal("100.00"), payment_status="unpaid",
        )
        duplicate = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Duplicate",
            counterparty=self.entity, category="Services", issue_date=date(2025, 1, 3),
            amount_without_vat=Decimal("100.00"), total_amount=Decimal("100.00"), payment_status="unpaid",
        )
        response = self.post_json(reverse("api:company_income_payment", args=[duplicate.pk]), {
            "payment_date": date.today().isoformat(), "bank_account": self.account.pk,
            "partial_payment": True, "settlement_amount": "20.00",
        })
        self.assertEqual(response.status_code, 200, response.content)
        response = self.post_json(reverse("api:company_record_reconcile_duplicate", args=[primary.pk]), {"duplicate_id": duplicate.pk})
        self.assertEqual(response.status_code, 400, response.content)
        self.account.refresh_from_db()
        self.assertEqual(self.account.current_balance, Decimal("120.00"))

    def test_paid_total_invoice_reports_net_and_remaining_base_for_one_service(self):
        service = self.create_service(["100.00", "50.00"])
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "billing_mode": "total",
            "base_amount": "100.00", "vat_amount": "23.00",
            "items": [{"procedure": service["procedures"][0]["id"], "amount": None}],
        })
        self.assertEqual(invoice.status_code, 201, invoice.content)
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Invoice payment",
            counterparty=self.entity, category="Services", amount_without_vat=Decimal("100.00"),
            vat_amount=Decimal("23.00"), total_amount=Decimal("123.00"),
            payment_status="paid", payment_date=date.today(), bank_account=self.account,
        )
        response = self.post_json(
            reverse("api:company_service_invoice_payment", args=[invoice.json()["id"]]),
            {"record_id": record.pk},
        )
        self.assertEqual(response.status_code, 200, response.content)
        service_row = self.client.get(reverse("api:company_services")).json()["services"][0]
        self.assertEqual(service_row["received"], "123.00")
        self.assertEqual(service_row["outstanding"], "50.00")
        summary = self.client.get(reverse("api:company_overview"), {"summary": "1"}).json()
        self.assertEqual(summary["serviceReceivables"]["knownOutstanding"], "50.00")
        self.assertEqual(summary["serviceActions"]["invoices"], [])

    def test_paid_total_invoice_spanning_services_does_not_invent_allocations(self):
        first = self.create_service(["100.00", "50.00"])
        second = self.create_service(["100.00", "50.00"])
        invoice = self.post_json(reverse("api:company_service_invoices"), {
            "request_key": str(uuid.uuid4()), "counterparty": self.entity.pk,
            "issue_date": "2025-01-03", "billing_mode": "total",
            "base_amount": "200.00",
            "items": [
                {"procedure": first["procedures"][0]["id"], "amount": None},
                {"procedure": second["procedures"][0]["id"], "amount": None},
            ],
        })
        self.assertEqual(invoice.status_code, 201, invoice.content)
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Invoice payment",
            counterparty=self.entity, category="Services", amount_without_vat=Decimal("200.00"),
            total_amount=Decimal("200.00"), payment_status="paid",
            payment_date=date.today(), bank_account=self.account,
        )
        response = self.post_json(
            reverse("api:company_service_invoice_payment", args=[invoice.json()["id"]]),
            {"record_id": record.pk},
        )
        self.assertEqual(response.status_code, 200, response.content)
        services = self.client.get(reverse("api:company_services")).json()["services"]
        self.assertTrue(all(row["received"] is None and row["outstanding"] is None for row in services))
        summary = self.client.get(reverse("api:company_overview"), {"summary": "1"}).json()
        self.assertEqual(summary["serviceReceivables"]["unknownCount"], 2)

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
