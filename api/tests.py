import json
import importlib
import os
import tempfile
import uuid
import zipfile
from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from cryptography.fernet import InvalidToken
from openpyxl import Workbook, load_workbook

from django.core.files.uploadedfile import SimpleUploadedFile
from django.apps import apps
from django.db import connection
from django.db.models import Sum
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from XPense.context_processors import _load_translation_file, load_translations
from tracker.models import (
    CompanyActivity,
    CompanyBankAccount,
    CompanyBankStatementAllocation,
    CompanyBankStatementLine,
    CompanyCounterparty,
    CompanyCostCenter,
    CompanyDocument,
    CompanyExpenseCategoryRule,
    CompanyFinancialRecord,
    CompanyEmployee,
    CompanyFiscalSettings,
    CompanyInfrastructure,
    CompanyMembership,
    CompanyMembershipInvitation,
    CompanyMileageExpense,
    CompanyProfile,
    CompanyPayrollCalculation,
    CompanyTimeEntrySettlement,
    CompanySavedView,
    CompanyTaxObligation,
    CompanyVehicle,
    Contribution,
    Goals,
    PersonalInvestment,
    PersonalBankStatementLine,
    Project,
    ProjectMember,
    ProjectMembershipInvitation,
    ProjectTax,
    Subscription,
    TeamExpenseAlert,
    Transaction,
)
from tracker.forms import CompanyFinancialRecordForm
from user.models import CustomUser, Team


class ApiFoundationTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="apiuser",
            email="api@example.com",
            password="StrongPass123!",
            language="en",
        )

    def test_health_is_public(self):
        response = self.client.get(reverse("api:health"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_bootstrap_requires_session(self):
        response = self.client.get(reverse("api:bootstrap"))

        self.assertIn(response.status_code, {401, 403})

    def test_translations_load_independently_of_working_directory(self):
        original_directory = os.getcwd()
        _load_translation_file.cache_clear()
        try:
            with tempfile.TemporaryDirectory() as directory:
                os.chdir(directory)
                self.assertEqual(load_translations("en")["dashboard"], "Dashboard")
                self.assertEqual(load_translations("pt")["dashboard"], "Painel")
        finally:
            os.chdir(original_directory)
            _load_translation_file.cache_clear()

    def test_bootstrap_returns_session_user_context(self):
        team = Team.objects.create(name="API Team", description="API", creator=self.user)
        team.users.add(self.user)
        transaction = Transaction.objects.create(
            user=self.user,
            description="Shared API dinner",
            amount=Decimal("20.00"),
            category="food",
            team=team,
        )
        TeamExpenseAlert.objects.create(
            team=team,
            transaction=transaction,
            recipient=self.user,
            actor=self.user,
            message="Unread",
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("api:bootstrap"))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["user"]["username"], "apiuser")
        self.assertEqual(payload["notifications"]["teamNotificationsUnreadCount"], 1)
        self.assertIn("dashboard", payload["translations"])

    def test_team_list_and_transaction_options_do_not_query_per_team(self):
        teammate = CustomUser.objects.create_user(username="teammate", email="teammate@example.com", password="pass")
        team = Team.objects.create(name="Team 0", description="", creator=self.user)
        team.users.add(self.user, teammate)
        self.client.force_login(self.user)
        urls = [reverse("api:teams"), reverse("api:transaction_options")]

        def fetch():
            with CaptureQueriesContext(connection) as queries:
                responses = [self.client.get(url) for url in urls]
            return responses, len(queries)

        _, initial_queries = fetch()
        for index in range(1, 5):
            team = Team.objects.create(name=f"Team {index}", description="", creator=self.user)
            team.users.add(self.user, teammate)

        responses, queries = fetch()
        self.assertEqual(queries, initial_queries)
        for response in responses:
            self.assertEqual(response.status_code, 200)
            teams = response.json()["teams"]
            self.assertEqual(len(teams), 5)
            self.assertTrue(all(item["membersCount"] == 2 for item in teams))
        self.assertEqual(
            [member["username"] for member in responses[0].json()["teams"][0]["members"]],
            ["apiuser", "teammate"],
        )

    def test_company_resource_pages_only_fetch_the_requested_page_without_search(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        for index in range(25):
            CompanyDocument.objects.create(profile=profile, uploaded_by=self.user, title=f"Invoice {index:02d}")
            CompanyFinancialRecord.objects.create(
                profile=profile, created_by=self.user, record_type="expense",
                description=f"Record {index:02d}", issue_date=date(2026, 7, 10),
                amount_without_vat=Decimal("1.00"), total_amount=Decimal("1.00"),
            )
        self.client.force_login(self.user)
        for resource, model in (("documents", CompanyDocument), ("records", CompanyFinancialRecord)):
            with self.subTest(resource=resource):
                with CaptureQueriesContext(connection) as queries:
                    response = self.client.get(reverse("api:company_resource_list", args=[resource]), {"page": 2})
                self.assertEqual(response.status_code, 200, response.content)
                payload = response.json()
                self.assertEqual(payload["pagination"]["total"], 25)
                self.assertEqual(payload["pagination"]["page"], 2)
                self.assertEqual(len(payload["items"]), 5)
                table = model._meta.db_table
                row_queries = [
                    query["sql"] for query in queries
                    if f'FROM "{table}"' in query["sql"] and f'"{table}"."id"' in query["sql"]
                    and "SELECT" in query["sql"] and "COUNT(" not in query["sql"]
                ]
                self.assertTrue(any("LIMIT 5 OFFSET 20" in sql for sql in row_queries), row_queries)
                self.assertFalse(any("LIMIT" not in sql for sql in row_queries), row_queries)

        response = self.client.get(reverse("api:company_resource_list", args=["documents"]), {"q": "invoice 24"})
        self.assertEqual(response.json()["pagination"]["total"], 1)

    def test_personal_dashboard_returns_only_current_user_rows(self):
        other = CustomUser.objects.create_user(
            username="otherapi",
            email="otherapi@example.com",
            password="StrongPass123!",
        )
        Transaction.objects.create(
            user=self.user,
            description="Coffee",
            amount=Decimal("3.50"),
            category="food",
            transaction_type="expense",
        )
        Transaction.objects.create(
            user=other,
            description="Hidden",
            amount=Decimal("100.00"),
            category="food",
            transaction_type="expense",
        )
        Subscription.objects.create(
            user=self.user,
            name="Music",
            category="entertainment",
            amount=Decimal("9.99"),
            periodicity="monthly",
            start_date=date(2020, 1, 1),
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("api:personal_dashboard"))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["currentBalance"], "-3.50")
        self.assertEqual(len(payload["transactions"]), 1)
        self.assertEqual(payload["transactions"][0]["description"], "Coffee")

    def test_dashboard_includes_team_contributions_for_current_user(self):
        team = Team.objects.create(name="Team API", description="Team", creator=self.user)
        team.users.add(self.user)
        transaction = Transaction.objects.create(
            user=self.user,
            description="Dinner",
            amount=Decimal("24.00"),
            category="food",
            team=team,
            transaction_type="expense",
        )
        Contribution.objects.create(
            transaction=transaction,
            user=self.user,
            amount=Decimal("12.00"),
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("api:personal_dashboard"))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["currentBalance"], "-12.00")
        self.assertEqual(payload["transactions"][0]["kind"], "contribution")

    def test_csrf_endpoint_sets_cookie(self):
        response = self.client.get(reverse("api:csrf"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("csrfToken", response.json())
        self.assertIn("csrftoken", response.cookies)

    def test_subscriptions_list_is_current_user_scoped_with_summary(self):
        other = CustomUser.objects.create_user(
            username="othersubapi",
            email="othersubapi@example.com",
            password="StrongPass123!",
        )
        Subscription.objects.create(
            user=self.user,
            name="Music",
            category="entertainment",
            amount=Decimal("10.00"),
            periodicity="monthly",
            start_date=date(2026, 1, 1),
        )
        Subscription.objects.create(
            user=other,
            name="Hidden",
            category="utilities",
            amount=Decimal("99.00"),
            periodicity="monthly",
            start_date=date(2026, 1, 1),
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("api:subscriptions"))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(len(payload["subscriptions"]), 1)
        self.assertEqual(payload["subscriptions"][0]["name"], "Music")
        self.assertEqual(payload["subscriptions"][0]["amount"], "10.00")
        self.assertEqual(payload["summary"]["monthlySpend"], "10.00")
        self.assertTrue(payload["categoryChoices"])

    def test_subscription_create_renew_cancel_and_delete(self):
        self.client.force_login(self.user)
        create_response = self.client.post(
            reverse("api:subscriptions"),
            data=json.dumps({
                "name": "Salary",
                "description": "Monthly income",
                "category": "salary",
                "amount": "1000.00",
                "periodicity": "monthly",
                "start_date": "2026-01-01",
                "is_active": True,
            }),
            content_type="application/json",
        )

        self.assertEqual(create_response.status_code, 201)
        subscription_id = create_response.json()["id"]

        renew_response = self.client.post(reverse("api:subscription_renew", args=[subscription_id]))

        self.assertEqual(renew_response.status_code, 200)
        self.assertTrue(Transaction.objects.filter(
            user=self.user,
            transaction_type="add",
            category="salary",
            amount=Decimal("1000.00"),
        ).exists())

        cancel_response = self.client.post(reverse("api:subscription_cancel", args=[subscription_id]))

        self.assertEqual(cancel_response.status_code, 200)
        self.assertFalse(cancel_response.json()["isActive"])

        delete_response = self.client.delete(reverse("api:subscription_detail", args=[subscription_id]))

        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(Subscription.objects.filter(pk=subscription_id).exists())

    def test_goal_create_update_delete_and_duplicate_category_validation(self):
        self.client.force_login(self.user)
        create_response = self.client.post(
            reverse("api:goals"),
            data=json.dumps({
                "name": "Emergency fund",
                "category": "savings",
                "description": "Cash buffer",
                "target_amount": "1000.00",
                "current_amount": "250.00",
                "target_date": "2026-12-31",
                "is_completed": False,
            }),
            content_type="application/json",
        )

        self.assertEqual(create_response.status_code, 201)
        goal_id = create_response.json()["id"]
        self.assertEqual(create_response.json()["progressValue"], 25.0)

        duplicate_response = self.client.post(
            reverse("api:goals"),
            data=json.dumps({
                "name": "Duplicate",
                "category": "savings",
                "target_amount": "500.00",
                "current_amount": "10.00",
                "target_date": "2026-12-31",
                "is_completed": False,
            }),
            content_type="application/json",
        )

        self.assertEqual(duplicate_response.status_code, 400)
        self.assertIn("active goal", duplicate_response.json()["detail"])

        update_response = self.client.patch(
            reverse("api:goal_detail", args=[goal_id]),
            data=json.dumps({
                "name": "Emergency fund",
                "category": "savings",
                "description": "Cash buffer",
                "target_amount": "1000.00",
                "current_amount": "1000.00",
                "target_date": "2026-12-31",
                "is_completed": False,
            }),
            content_type="application/json",
        )

        self.assertEqual(update_response.status_code, 200)
        self.assertTrue(update_response.json()["isCompleted"])

        other = CustomUser.objects.create_user(
            username="othergoalapi",
            email="othergoalapi@example.com",
            password="StrongPass123!",
        )
        other_goal = Goals.objects.create(
            user=other,
            name="Hidden",
            category="food",
            target_amount=Decimal("100.00"),
            current_amount=Decimal("10.00"),
            target_date=date(2026, 12, 31),
        )

        isolated_response = self.client.get(reverse("api:goal_detail", args=[other_goal.pk]))

        self.assertEqual(isolated_response.status_code, 404)

        delete_response = self.client.delete(reverse("api:goal_detail", args=[goal_id]))

        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(Goals.objects.filter(pk=goal_id).exists())

    def test_investments_are_user_scoped_and_return_an_indicative_projection(self):
        other = CustomUser.objects.create_user(
            username="otherinvestmentapi",
            email="otherinvestmentapi@example.com",
            password="StrongPass123!",
        )
        PersonalInvestment.objects.create(
            user=other,
            name="Hidden plan",
            investment_type="term_deposit",
            entity="Hidden bank",
            initial_amount=Decimal("1000.00"),
            current_value=Decimal("1000.00"),
            start_date=date(2026, 1, 1),
        )
        self.client.force_login(self.user)

        create_response = self.client.post(
            reverse("api:investments"),
            data=json.dumps({
                "name": "Savings certificate",
                "investment_type": "savings_certificate",
                "entity": "IGCP",
                "account_reference": "Plan 1",
                "initial_amount": "1000.00",
                "current_value": "1040.00",
                "start_date": "2026-01-01",
                "end_date": "2028-01-01",
                "annual_interest_rate": "3.5000",
                "rate_mode": "step",
                "rate_schedule": json.dumps([
                    {"effectiveDate": "2027-01-01", "annualRate": "4.0000"},
                ]),
                "interest_compounds": True,
                "compounding_frequency": "annually",
                "annual_fee_rate": "0.1000",
                "estimated_tax_rate": "28.0000",
                "status": "active",
            }),
            content_type="application/json",
        )

        self.assertEqual(create_response.status_code, 201)
        payload = create_response.json()
        investment_id = payload["id"]
        self.assertEqual(payload["currentValue"], "1040.00")
        self.assertEqual(payload["rateSchedule"][0]["annualRate"], "4.0000")
        self.assertTrue(payload["projection"]["isIndicative"])
        self.assertIn("projectedValue", payload["projection"])

        list_response = self.client.get(reverse("api:investments"))
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()["investments"]), 1)
        self.assertEqual(list_response.json()["summary"]["totalCurrentValue"], "1040.00")

        isolated_response = self.client.get(reverse("api:investment_detail", args=[
            PersonalInvestment.objects.get(user=other).pk,
        ]))
        self.assertEqual(isolated_response.status_code, 404)

        update_response = self.client.patch(
            reverse("api:investment_detail", args=[investment_id]),
            data=json.dumps({
                "name": "Savings certificate",
                "investment_type": "savings_certificate",
                "entity": "IGCP",
                "account_reference": "Plan 1",
                "initial_amount": "1000.00",
                "current_value": "1050.00",
                "start_date": "2026-01-01",
                "end_date": "2028-01-01",
                "annual_interest_rate": "3.5000",
                "rate_mode": "fixed",
                "rate_schedule": "[]",
                "interest_compounds": False,
                "compounding_frequency": "none",
                "annual_fee_rate": "0",
                "estimated_tax_rate": "0",
                "status": "active",
            }),
            content_type="application/json",
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertFalse(update_response.json()["interestCompounds"])
        self.assertEqual(update_response.json()["compoundingFrequency"], "none")

        delete_response = self.client.delete(reverse("api:investment_detail", args=[investment_id]))
        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(PersonalInvestment.objects.filter(pk=investment_id).exists())

    def test_company_qr_scan_creates_document_and_record_for_owner(self):
        CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        self.client.force_login(self.user)
        receipt = SimpleUploadedFile("receipt.jpg", b"fake image", content_type="image/jpeg")

        response = self.client.post(
            reverse("api:company_receipt_scan"),
            data={
                "qr_payload": "A:123456789*B:987654321*F:20260706*G:FT 1/1*I7:10.00*N:2.30*O:12.30*S:TB;;12.30",
                "receipt_photo": receipt,
            },
        )

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["record"]["totalAmount"], "12.30")
        self.assertEqual(payload["document"]["extractedTotal"], "12.30")
        self.assertTrue(CompanyDocument.objects.filter(profile__owner=self.user).exists())
        self.assertTrue(CompanyFinancialRecord.objects.filter(profile__owner=self.user, total_amount=Decimal("12.30")).exists())

    def test_issued_invoice_qr_creates_receipt_and_tracks_account_balance(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        customer = CompanyCounterparty.objects.create(profile=profile, kind="customer", name="Client", nif="987654321")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("100.00"))
        self.client.force_login(self.user)
        response = self.client.post(reverse("api:company_receipt_scan"), {
            "invoice_direction": "issued",
            "qr_payload": "A:123456789*B:987654321*F:20260706*G:FT 1/1*I7:100.00*N:23.00*O:123.00*P:10.00",
            "source_url": "https://example.com/invoice.pdf",
            "bank_account": account.pk,
        })
        self.assertEqual(response.status_code, 201, response.content)
        record = profile.financial_records.get(pk=response.json()["record"]["id"])
        account.refresh_from_db()
        self.assertEqual(record.record_type, "income")
        self.assertEqual(record.payment_status, "paid")
        self.assertEqual(record.counterparty, customer)
        self.assertEqual(record.total_amount, Decimal("113.00"))
        self.assertEqual(record.withholding_amount, Decimal("10.00"))
        self.assertEqual(record.document.document_type, "issued_invoice")
        self.assertEqual(record.document.source_url, "https://example.com/invoice.pdf")
        self.assertEqual(record.fiscal_breakdown["withholdingAmount"], "10.00")
        self.assertFalse(profile.financial_records.filter(calculation_source="qr_withholding").exists())
        self.assertEqual(account.current_balance, Decimal("213.00"))

        detail_url = reverse("api:company_resource_detail", args=["records", record.pk])
        fields = self.client.get(detail_url).json()["fields"]
        data = {field["name"]: field["value"] for field in fields}
        data["payment_status"] = "unpaid"
        response = self.client.patch(detail_url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("100.00"))
        data["payment_status"] = "paid"
        response = self.client.patch(detail_url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("213.00"))
        self.assertEqual(self.client.delete(detail_url).status_code, 204)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("100.00"))

    def test_issued_invoice_qr_creates_customer_and_rejects_invalid_direction_or_employee(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        self.client.force_login(self.user)
        url = reverse("api:company_receipt_scan")
        data = {
            "invoice_direction": "issued",
            "qr_payload": "A:123456789*B:987654321*F:20260706*G:FT 1/1*I7:10.00*N:2.30*O:12.30",
            "source_url": "https://example.com/invoice.pdf",
        }
        self.assertEqual(self.client.post(url, {**data, "payer_employee": employee.pk}).status_code, 400)
        self.assertEqual(self.client.post(url, {**data, "invoice_direction": "invalid"}).status_code, 400)
        self.assertFalse(profile.financial_records.exists())
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 201, response.content)
        record = profile.financial_records.get(pk=response.json()["record"]["id"])
        self.assertEqual(record.counterparty.nif, "987654321")
        self.assertEqual(record.counterparty.kind, "customer")
        self.assertEqual(profile.counterparties.count(), 1)

    def test_company_nipc_forces_issued_invoice_even_when_received_is_requested(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="PT 123456789")
        self.client.force_login(self.user)
        url = reverse("api:company_receipt_scan")
        data = {
            "qr_payload": "A:123456789*B:987654321*F:20260706*G:FT 1/1*I7:10.00*N:2.30*O:12.30",
            "source_url": "https://example.com/invoice.pdf",
        }
        for direction in ("received", ""):
            response = self.client.post(url, {**data, "invoice_direction": direction})
            self.assertEqual(response.status_code, 201, response.content)
            record = profile.financial_records.get(pk=response.json()["record"]["id"])
            self.assertEqual(record.record_type, "income")
            self.assertEqual(record.document.document_type, "issued_invoice")
            self.assertEqual(record.counterparty.nif, "987654321")
        self.assertFalse(profile.financial_records.filter(record_type="expense").exists())
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        self.assertEqual(self.client.post(url, {**data, "payer_employee": employee.pk}).status_code, 400)
        no_buyer = data["qr_payload"].replace("B:987654321*", "")
        response = self.client.post(url, {**data, "qr_payload": no_buyer})
        self.assertEqual(response.status_code, 201, response.content)
        self.assertIsNone(profile.financial_records.get(pk=response.json()["record"]["id"]).counterparty)

    def test_company_document_can_be_created_with_link(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        self.client.force_login(self.user)
        fields = self.client.get(reverse("api:company_resource_form", args=["documents"])).json()["fields"]
        self.assertEqual(next(field for field in fields if field["name"] == "source_url")["type"], "url")
        response = self.client.post(reverse("api:company_resource_list", args=["documents"]), {
            "title": "Issued invoice", "document_type": "issued_invoice",
            "source_url": "https://example.com/invoice.pdf",
            "status": "to_review", "accounting_status": "to_review",
        })
        self.assertEqual(response.status_code, 201, response.content)
        document = profile.documents.get()
        self.assertEqual(document.source_url, "https://example.com/invoice.pdf")
        self.assertFalse(document.file)
        detail = self.client.get(reverse("api:company_resource_detail", args=["documents", document.pk])).json()
        self.assertEqual(detail["documentLinking"]["externalUrl"], document.source_url)

    def test_company_document_requires_file_or_link_and_accepts_entity_identifier(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        supplier = CompanyCounterparty.objects.create(
            profile=profile,
            kind="supplier",
            name="Fornecedor Existente",
            nif="123456789",
        )
        self.client.force_login(self.user)
        url = reverse("api:company_resource_list", args=["documents"])
        base_data = {
            "title": "Fatura recebida",
            "document_type": "received_invoice",
            "status": "to_review",
            "accounting_status": "to_review",
        }

        response = self.client.post(url, base_data)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("file", response.json()["errors"])
        self.assertIn("source_url", response.json()["errors"])

        uploaded_file = SimpleUploadedFile("invoice.pdf", b"invoice", content_type="application/pdf")
        response = self.client.post(url, {**base_data, "file": uploaded_file, "counterparty": supplier.pk})
        self.assertEqual(response.status_code, 201, response.content)
        document = profile.documents.latest("pk")
        self.assertTrue(document.file)
        self.assertEqual(document.counterparty, supplier)

        base_data["title"] = "Fatura sem fornecedor guardado"
        response = self.client.post(url, {
            **base_data,
            "source_url": "https://example.com/invoice-2.pdf",
            "extracted_supplier_nif": "PT123456789",
        })
        self.assertEqual(response.status_code, 201, response.content)
        document = profile.documents.latest("pk")
        self.assertEqual(document.extracted_supplier_nif, "PT123456789")
        self.assertIsNone(document.counterparty)

    def test_receipt_scan_withholding_creates_single_payable_and_net_supplier_payment(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="987654321")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        self.client.force_login(self.user)
        qr = "A:123456789*B:987654321*C:PT*D:FR*E:N*F:20261125*G:FR 1/82*I1:PT*I2:311.69*N:0.00*O:311.69*P:71.69"
        response = self.client.post(reverse("api:company_receipt_scan"), {
            "qr_payload": qr, "source_url": "https://example.com/receipt.pdf", "bank_account": account.pk,
        })
        self.assertEqual(response.status_code, 201, response.content)
        expense = profile.financial_records.get(pk=response.json()["record"]["id"])
        liability = profile.financial_records.get(calculation_source="qr_withholding", calculation_source_id=expense.pk)
        account.refresh_from_db()
        self.assertEqual(expense.withholding_amount, Decimal("71.69"))
        self.assertEqual(expense.total_amount, Decimal("240.00"))
        self.assertEqual(expense.fiscal_breakdown["withholdingAmount"], "71.69")
        self.assertEqual(account.current_balance, Decimal("760.00"))
        self.assertEqual(liability.total_amount, Decimal("71.69"))
        self.assertEqual(liability.due_date, date(2026, 12, 20))
        self.assertTrue(liability.is_scheduled)
        self.assertEqual(liability.payment_status, "unpaid")
        self.assertFalse(profile.tax_obligations.filter(payment_entity__icontains="Tribut").exists())

        url = reverse("api:company_resource_detail", args=["records", expense.pk])
        fields = self.client.get(url).json()["fields"]
        data = {field["name"]: field["value"] for field in fields}
        data["description"] = "Updated description"
        response = self.client.patch(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        expense.refresh_from_db()
        self.assertEqual(expense.withholding_amount, Decimal("71.69"))
        self.assertEqual(expense.total_amount, Decimal("240.00"))
        self.assertEqual(profile.financial_records.filter(calculation_source="qr_withholding").count(), 1)

        schedule_url = reverse("api:company_scheduled_records")
        response = self.client.post(schedule_url, {
            "record_ids": [liability.pk], "fallback_bank_account": account.pk,
        }, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["executedCount"], 1)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("688.31"))
        response = self.client.post(schedule_url, {
            "record_ids": [liability.pk], "fallback_bank_account": account.pk,
        }, content_type="application/json")
        self.assertEqual(response.json()["executedCount"], 0)
        data["withholding_rate"] = "0.00"
        response = self.client.patch(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 409)

    def test_receipt_scan_rejects_invalid_withholding_without_side_effects(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        self.client.force_login(self.user)
        for value in ("", "invalid", "-1", "12.31", "NaN", "1.001"):
            with self.subTest(value=value):
                response = self.client.post(reverse("api:company_receipt_scan"), {
                    "qr_payload": f"A:123456789*F:20260706*I7:10.00*N:2.30*O:12.30*P:{value}",
                    "source_url": "https://example.com/receipt.pdf",
                })
                self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(profile.financial_records.exists())
        self.assertFalse(profile.documents.exists())

    def test_employee_paid_receipt_reimburses_only_net_supplier_payment(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        self.client.force_login(self.user)
        response = self.client.post(reverse("api:company_receipt_scan"), {
            "qr_payload": "A:123456789*F:20261125*G:FR 1/1*I2:311.69*N:0.00*O:311.69*P:71.69",
            "source_url": "https://example.com/receipt.pdf",
            "payer_employee": employee.pk,
        })
        self.assertEqual(response.status_code, 201, response.content)
        record = profile.financial_records.get(pk=response.json()["record"]["id"])
        self.assertEqual(record.total_amount, Decimal("240.00"))
        self.assertEqual(record.payer_employee_id, employee.pk)
        self.assertEqual(self.client.get(reverse("api:company_overview")).json()["alerts"]["employeeBalances"][0]["total"], "240.00")
        self.assertEqual(profile.financial_records.get(calculation_source="qr_withholding").total_amount, Decimal("71.69"))

    def test_receipt_withholding_tracks_source_edits_and_cancellation(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        self.client.force_login(self.user)
        response = self.client.post(reverse("api:company_receipt_scan"), {
            "qr_payload": "A:123456789*F:20261125*G:FR 1/1*I2:1000.00*N:0.00*O:1000.00*P:1.01",
            "source_url": "https://example.com/receipt.pdf",
        })
        self.assertEqual(response.status_code, 201, response.content)
        record = profile.financial_records.get(pk=response.json()["record"]["id"])
        url = reverse("api:company_resource_detail", args=["records", record.pk])
        data = {field["name"]: field["value"] for field in self.client.get(url).json()["fields"]}
        data["description"] = "Updated"
        response = self.client.patch(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        record.refresh_from_db()
        self.assertEqual(record.withholding_amount, Decimal("1.01"))
        self.assertEqual(record.total_amount, Decimal("998.99"))
        data["amount_without_vat"] = "2000.00"
        response = self.client.patch(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        liability = profile.financial_records.get(calculation_source="qr_withholding")
        self.assertEqual(liability.total_amount, Decimal("2.00"))
        data["payment_status"] = "cancelled"
        response = self.client.patch(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(profile.financial_records.filter(calculation_source="qr_withholding").exists())
        self.assertFalse(profile.tax_obligations.filter(payment_entity__icontains="Tribut").exists())

    def test_legacy_receipt_scan_creates_withholding_movement(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        self.client.force_login(self.user)
        response = self.client.post(reverse("tracker:company_scan_receipt"), {
            "qr_payload": "A:123456789*F:20261125*G:FR 1/1*I2:311.69*N:0.00*O:311.69*P:71.69",
            "source_url": "https://example.com/receipt.pdf",
        })
        self.assertEqual(response.status_code, 302)
        expense = profile.financial_records.get(calculation_source="qr_invoice")
        self.assertEqual(expense.total_amount, Decimal("240.00"))
        self.assertEqual(expense.withholding_amount, Decimal("71.69"))
        self.assertEqual(profile.financial_records.get(calculation_source="qr_withholding").total_amount, Decimal("71.69"))
        self.assertFalse(profile.tax_obligations.filter(payment_entity__icontains="Tribut").exists())

    def test_scanned_withholding_is_not_repeated_in_monthly_obligation(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Other supplier",
            issue_date=date(2026, 11, 1), amount_without_vat=Decimal("100.00"),
            withholding_amount=Decimal("23.00"), total_amount=Decimal("77.00"),
            category="Services", payment_status="paid",
        )
        self.client.force_login(self.user)
        response = self.client.post(reverse("api:company_receipt_scan"), {
            "qr_payload": "A:123456789*F:20261125*G:FR 1/1*I2:311.69*N:0.00*O:311.69*P:71.69",
            "source_url": "https://example.com/receipt.pdf",
        })
        self.assertEqual(response.status_code, 201, response.content)
        obligation = profile.tax_obligations.get(payment_entity__icontains="Tribut")
        self.assertEqual(obligation.estimated_amount, Decimal("23.00"))
        for _ in range(2):
            response = self.client.post(
                reverse("api:company_fiscal_calculator"),
                {"action": "seed_period_obligations", "year": "2026", "month": "11"},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 201, response.content)
            obligation.refresh_from_db()
            self.assertEqual(obligation.estimated_amount, Decimal("23.00"))
            self.assertEqual(profile.tax_obligations.filter(payment_entity__icontains="Tribut").count(), 1)

    def test_withholding_follows_supplier_payment_date(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        self.client.force_login(self.user)
        response = self.client.post(reverse("api:company_receipt_scan"), {
            "qr_payload": "A:123456789*F:20261125*G:FR 1/1*I2:311.69*N:0.00*O:311.69*P:71.69",
            "source_url": "https://example.com/receipt.pdf",
        })
        self.assertEqual(response.status_code, 201, response.content)
        record_id = response.json()["record"]["id"]
        url = reverse("api:company_resource_detail", args=["records", record_id])
        data = {field["name"]: field["value"] for field in self.client.get(url).json()["fields"]}
        data["payment_date"] = "2026-12-05"
        response = self.client.patch(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        liability = profile.financial_records.get(calculation_source="qr_withholding")
        self.assertEqual(liability.issue_date, date(2026, 12, 5))
        self.assertEqual(liability.due_date, date(2027, 1, 20))
        self.assertFalse(profile.tax_obligations.filter(payment_entity__icontains="Tribut").exists())

        data.update(payment_status="unpaid", is_scheduled=True, scheduled_for="2026-12-05", bank_account=str(account.pk))
        response = self.client.patch(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(profile.financial_records.filter(calculation_source="qr_withholding").exists())
        response = self.client.post(reverse("api:company_scheduled_records"), {
            "record_ids": [record_id],
        }, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["executedCount"], 1)
        liability = profile.financial_records.get(calculation_source="qr_withholding")
        self.assertEqual(liability.issue_date, date.today())
        self.assertEqual(liability.total_amount, Decimal("71.69"))
        self.assertFalse(profile.tax_obligations.filter(payment_entity__icontains="Tribut").exists())

    def test_reconciling_unpaid_supplier_creates_withholding_for_payment_month(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main")
        self.client.force_login(self.user)
        response = self.client.post(reverse("api:company_receipt_scan"), {
            "qr_payload": "A:123456789*F:20261125*G:FR 1/1*I2:311.69*N:0.00*O:311.69*P:71.69",
            "source_url": "https://example.com/receipt.pdf",
        })
        self.assertEqual(response.status_code, 201, response.content)
        record_id = response.json()["record"]["id"]
        url = reverse("api:company_resource_detail", args=["records", record_id])
        data = {field["name"]: field["value"] for field in self.client.get(url).json()["fields"]}
        data["payment_status"] = "unpaid"
        self.assertEqual(self.client.patch(url, data, content_type="application/json").status_code, 200)
        line = CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2026, 12, 5),
            label="Supplier", amount=Decimal("-240.00"), import_fingerprint="withholding-match",
        )
        response = self.client.post(reverse("api:company_bank_reconciliation"), {
            "action": "match", "line_id": line.pk, "record_id": record_id,
        }, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        liability = profile.financial_records.get(calculation_source="qr_withholding")
        self.assertEqual(liability.issue_date, date(2026, 12, 5))
        self.assertEqual(liability.due_date, date(2027, 1, 20))
        self.assertFalse(profile.tax_obligations.filter(payment_entity__icontains="Tribut").exists())

    def test_company_bank_reconciliation_imports_and_matches_owner_rows(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        bank_account = CompanyBankAccount.objects.create(
            profile=profile,
            label="Main",
            current_balance=Decimal("100.00"),
        )
        record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Supplier invoice",
            issue_date=date(2026, 7, 6),
            amount_without_vat=Decimal("10.00"),
            vat_amount=Decimal("2.30"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("12.30"),
            category="operations",
            payment_status="unpaid",
        )
        csv_file = SimpleUploadedFile(
            "statement.csv",
            b"date,label,reference,amount\n2026-07-06,Supplier invoice,ABC,-12.30\n",
            content_type="text/csv",
        )
        self.client.force_login(self.user)

        import_response = self.client.post(
            reverse("api:company_bank_reconciliation"),
            data={
                "action": "import",
                "bank_account": str(bank_account.pk),
                "statement_file": csv_file,
            },
        )

        self.assertEqual(import_response.status_code, 201)
        self.assertEqual(import_response.json()["unmatchedCount"], 1)
        line_id = import_response.json()["lineRows"][0]["line"]["id"]

        match_response = self.client.post(
            reverse("api:company_bank_reconciliation"),
            data=json.dumps({
                "action": "match",
                "line_id": str(line_id),
                "record_id": str(record.pk),
            }),
            content_type="application/json",
        )

        self.assertEqual(match_response.status_code, 200)
        self.assertEqual(match_response.json()["matchedCount"], 1)
        record.refresh_from_db()
        self.assertEqual(record.payment_status, "paid")
        self.assertIsNotNone(record.bank_reconciled_at)

    def test_company_bank_reconciliation_supports_one_line_for_multiple_records(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Grouped")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("100.00"))
        records = [
            CompanyFinancialRecord.objects.create(
                profile=profile, record_type="expense", description=label, issue_date=date(2026, 7, 1),
                total_amount=amount, category="operations", payment_status="unpaid", bank_account=account,
            )
            for label, amount in (("A", Decimal("20.00")), ("B", Decimal("40.00")))
        ]
        line = CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2026, 7, 2),
            label="Combined", amount=Decimal("-60.00"), import_fingerprint="group-line",
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("api:company_bank_reconciliation"),
            data=json.dumps({"action": "match", "line_ids": [line.pk], "record_ids": [record.pk for record in records]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(CompanyBankStatementAllocation.objects.filter(line=line).count(), 2)
        self.assertEqual(
            {record.payment_status for record in CompanyFinancialRecord.objects.filter(pk__in=[item.pk for item in records])},
            {"paid"},
        )

    def test_group_reconciliation_lists_paid_salary_and_mileage_records(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Grouped payroll")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        records = [
            CompanyFinancialRecord.objects.create(
                profile=profile, record_type="payroll" if index == 0 else "expense",
                description=description, issue_date=date(2026, 11, 30),
                total_amount=amount, category="Pessoal", payment_status="paid",
                payment_date=date(2026, 11, 30), bank_account=account,
                calculation_source="payroll_net" if index == 0 else "mileage",
            )
            for index, (description, amount) in enumerate((
                ("Salário - João", Decimal("286.83")),
                ("Quilómetros - João", Decimal("242.40")),
            ))
        ]
        line = CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2026, 11, 30),
            label="João Jesus", amount=Decimal("-529.23"), import_fingerprint="payroll-miles-line",
        )
        self.client.force_login(self.user)

        payload = self.client.get(reverse("api:company_bank_reconciliation")).json()
        self.assertEqual(
            {item["id"] for item in payload["pendingRecords"]},
            {record.pk for record in records},
        )
        response = self.client.post(
            reverse("api:company_bank_reconciliation"),
            data=json.dumps({
                "action": "match",
                "line_ids": [line.pk],
                "record_ids": [record.pk for record in records],
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(CompanyBankStatementAllocation.objects.filter(line=line).count(), 2)

    def test_existing_payroll_without_bank_match_is_available_for_reconciliation(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Payroll")
        salary = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="payroll",
            description="Salário líquido",
            issue_date=date(2026, 11, 1),
            total_amount=Decimal("286.83"),
            category="Pessoal",
            payment_status="paid",
            payment_date=date(2026, 11, 30),
            calculation_source="payroll_net",
            bank_reconciled_at=timezone.now(),
        )
        self.client.force_login(self.user)

        payload = self.client.get(reverse("api:company_bank_reconciliation")).json()
        self.assertNotIn(salary.pk, {item["id"] for item in payload["pendingRecords"]})

        salary.bank_reconciled_at = None
        salary.save(update_fields=["bank_reconciled_at"])
        payload = self.client.get(reverse("api:company_bank_reconciliation")).json()
        self.assertIn(salary.pk, {item["id"] for item in payload["pendingRecords"]})

    def test_group_reconciliation_lock_clause_targets_base_rows_only(self):
        line_query = (
            CompanyBankStatementLine.objects.select_for_update(of=("self",))
            .select_related("bank_account")
            .filter(pk=1)
        ).query
        record_query = (
            CompanyFinancialRecord.objects.select_for_update(of=("self",))
            .select_related("bank_account")
            .filter(pk=1)
        ).query
        self.assertEqual(line_query.select_for_update_of, ("self",))
        self.assertEqual(record_query.select_for_update_of, ("self",))

    def test_company_bank_reconciliation_supports_multiple_lines_and_partial_remainder(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Split")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Invoice", issue_date=date(2026, 7, 1),
            total_amount=Decimal("100.00"), category="operations", payment_status="unpaid", bank_account=account,
        )
        lines = [
            CompanyBankStatementLine.objects.create(
                profile=profile, bank_account=account, transaction_date=date(2026, 7, day),
                label=f"Part {day}", amount=amount, import_fingerprint=f"split-line-{day}",
            )
            for day, amount in ((2, Decimal("-25.00")), (3, Decimal("-15.00")))
        ]
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("api:company_bank_reconciliation"),
            data=json.dumps({
                "action": "match", "line_ids": [line.pk for line in lines],
                "record_ids": [record.pk], "allow_partial": True,
            }),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        record.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual(record.payment_status, "partial")
        self.assertEqual(record.settlement_remaining, Decimal("60.00"))
        self.assertEqual(record.payment_date, date(2026, 7, 3))
        self.assertEqual(account.current_balance, Decimal("960.00"))
        remainder = CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2026, 7, 4),
            label="Remainder", amount=Decimal("-60.00"), import_fingerprint="split-remainder",
        )
        completed = self.client.post(
            reverse("api:company_bank_reconciliation"),
            data=json.dumps({
                "action": "match", "line_ids": [remainder.pk], "record_ids": [record.pk],
            }),
            content_type="application/json",
        )
        self.assertEqual(completed.status_code, 200, completed.content)
        record.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual((record.payment_status, record.settlement_remaining), ("paid", Decimal("0.00")))
        self.assertIsNotNone(record.bank_reconciled_at)
        self.assertEqual(record.settlement_movements.count(), 2)
        self.assertEqual(account.current_balance, Decimal("900.00"))

    def test_company_bank_reconciliation_creates_a_missing_movement(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Unmatched")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("100.00"))
        line = CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2026, 7, 2),
            label="Unknown supplier", amount=Decimal("-25.00"), import_fingerprint="create-record",
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("api:company_bank_reconciliation"),
            data=json.dumps({
                "action": "create", "line_id": line.pk,
                "description": "Office supplies", "category": "Office",
            }),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        record = profile.financial_records.get()
        line.refresh_from_db()
        self.assertEqual((record.description, record.payment_status, record.payment_date), (
            "Office supplies", "paid", date(2026, 7, 2),
        ))
        self.assertEqual(line.status, "matched")
        self.assertEqual(CompanyBankStatementAllocation.objects.get(line=line).record, record)

    def test_personal_bank_statement_can_import_and_split_a_line_into_movements(self):
        self.client.force_login(self.user)
        csv_file = SimpleUploadedFile(
            "statement.csv",
            b"date,description,amount\n2026-07-06,Groceries,-30.00\n",
            content_type="text/csv",
        )
        imported = self.client.post(
            reverse("api:personal_bank_statement"),
            {"action": "import", "statement_file": csv_file},
        )
        self.assertEqual(imported.status_code, 201, imported.content)
        line = PersonalBankStatementLine.objects.get(user=self.user)
        category = Transaction.load_choices("category.json", self.user.language)[0][0]
        for amount in ("12.00", "18.00"):
            response = self.client.post(
                reverse("api:personal_bank_statement"),
                data=json.dumps({
                    "action": "create", "line_id": line.pk, "amount": amount,
                    "category": category, "description": f"Part {amount}",
                }),
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 201, response.content)
        line.refresh_from_db()
        self.assertEqual(line.status, "matched")
        self.assertEqual(line.allocations.count(), 2)
        self.assertTrue(
            all(item.transaction.date.date() == date(2026, 7, 6) for item in line.allocations.select_related("transaction"))
        )

    def test_revolut_xlsx_import_uses_completed_date_and_skips_pending_rows(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append([
            "index", "Type", "Product", "Started Date", "Completed Date",
            "Description", "Amount", "Fee", "Currency", "State", "Balance",
        ])
        sheet.append([
            0, "Card Payment", "Current", "2026-11-28 17:06:49",
            "2026-12-01 09:18:09", "Amazon", -319, 0, "EUR", "COMPLETED", 13.2,
        ])
        sheet.append([
            1, "Transfer", "Current", "2026-12-02 10:00:00",
            "2026-12-02 10:00:01", "Pending transfer", 25, 0, "EUR", "PENDING", 38.2,
        ])
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:personal_bank_statement"),
            {
                "action": "import",
                "statement_file": SimpleUploadedFile(
                    "account-statement.xlsx", output.read(),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
        )

        self.assertEqual(response.status_code, 201, response.content)
        line = PersonalBankStatementLine.objects.get(user=self.user)
        self.assertEqual(line.transaction_date, date(2026, 12, 1))
        self.assertEqual(line.amount, Decimal("-319.00"))
        self.assertEqual(str(line.label), "Amazon")
        self.assertEqual(str(line.reference), "0")

    def test_company_member_invitation_requires_invited_user_acceptance(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        other = CustomUser.objects.create_user(
            username="invitee",
            email="invitee@example.com",
            password="StrongPass123!",
        )
        self.client.force_login(self.user)

        create_response = self.client.post(
            reverse("api:company_resource_list", args=["members"]),
            data=json.dumps({
                "user_identifier": other.username,
                "access_role": CompanyMembership.ROLE_EMPLOYEE,
                "can_manage_records": True,
                "can_manage_documents": True,
                "is_active": True,
                "create_employee_record": True,
            }),
            content_type="application/json",
        )

        self.assertEqual(create_response.status_code, 201)
        self.assertFalse(CompanyMembership.objects.filter(profile=profile, user=other).exists())
        invitation = CompanyMembershipInvitation.objects.get(profile=profile, invited_user=other)

        self.client.force_login(other)
        accept_response = self.client.post(
            reverse("api:company_invitation_respond", args=[invitation.pk]),
            data=json.dumps({"action": "accept"}),
            content_type="application/json",
        )

        self.assertEqual(accept_response.status_code, 200)
        self.assertTrue(CompanyMembership.objects.filter(profile=profile, user=other).exists())
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, CompanyMembershipInvitation.STATUS_ACCEPTED)

    def test_company_activities_can_be_filtered_snoozed_and_completed(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        activity = CompanyActivity.objects.create(
            profile=profile,
            assigned_to=self.user,
            activity_type="review",
            target_type="record",
            target_id=1,
            summary="Review record",
            due_date=date(2026, 7, 1),
            dedupe_key="test-review-record",
        )
        CompanyActivity.objects.create(
            profile=profile,
            activity_type="todo",
            target_type="document",
            target_id=2,
            summary="Already done",
            due_date=date(2026, 7, 2),
            status="done",
            dedupe_key="test-done-document",
        )
        self.client.force_login(self.user)

        list_response = self.client.get(reverse("api:company_activities"), {"status": "open"})

        self.assertEqual(list_response.status_code, 200)
        payload = list_response.json()
        self.assertEqual(len(payload["activities"]), 1)
        self.assertEqual(payload["activities"][0]["id"], activity.pk)
        self.assertEqual(payload["counts"]["open"], 1)
        self.assertEqual(payload["counts"]["done"], 1)

        snooze_response = self.client.post(
            reverse("api:company_activities"),
            data=json.dumps({"activity_id": str(activity.pk), "action": "snooze"}),
            content_type="application/json",
        )

        self.assertEqual(snooze_response.status_code, 200, snooze_response.content)
        activity.refresh_from_db()
        self.assertGreater(activity.due_date, date(2026, 7, 1))

        done_response = self.client.post(
            reverse("api:company_activities"),
            data=json.dumps({"activity_id": str(activity.pk), "action": "done"}),
            content_type="application/json",
        )

        self.assertEqual(done_response.status_code, 200, done_response.content)
        activity.refresh_from_db()
        self.assertEqual(activity.status, "done")
        self.assertIsNotNone(activity.completed_at)

    def test_company_core_resources_can_be_created_and_updated(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        CompanyCostCenter.objects.create(profile=profile, name="Admin")
        self.client.force_login(self.user)

        resources = [
            (
                "cost-centers",
                CompanyCostCenter,
                {"name": "Operations"},
                {"name": "Operations updated"},
                "name",
                "Operations updated",
            ),
            (
                "employees",
                CompanyEmployee,
                {
                    "name": "Worker",
                    "nif": "123456789",
                    "niss": "12345678901",
                    "role": "employee",
                    "contract_type": "Full-time",
                    "default_gross_salary": "1200.00",
                    "is_active": True,
                    "notes": "Payroll",
                },
                {"name": "Worker Updated"},
                "name",
                "Worker Updated",
            ),
            (
                "vehicles",
                CompanyVehicle,
                {
                    "label": "Service car",
                    "plate": "AA-00-AA",
                    "ownership": "company",
                    "default_rate_per_km": "0.3600",
                    "is_active": True,
                    "notes": "Mileage",
                },
                {"label": "Service car updated"},
                "label",
                "Service car updated",
            ),
            (
                "infrastructures",
                CompanyInfrastructure,
                {
                    "label": "Main office",
                    "kind": "office",
                    "location": "Lisbon",
                    "reference": "HQ-01",
                    "monthly_cost": "850.00",
                    "is_active": True,
                    "notes": "Lease and utilities",
                },
                {"label": "Main office updated"},
                "label",
                "Main office updated",
            ),
            (
                "bank-accounts",
                CompanyBankAccount,
                {
                    "label": "Main bank",
                    "bank_name": "Bank",
                    "iban": "PT50000000000000000000000",
                    "opening_balance": "100.00",
                    "current_balance": "150.00",
                    "is_default": True,
                    "notes": "Reconciliation",
                },
                {"label": "Main bank updated"},
                "label",
                "Main bank updated",
            ),
            (
                "counterparties",
                CompanyCounterparty,
                {
                    "kind": "supplier",
                    "name": "Supplier",
                    "nif": "987654321",
                    "address": "Street",
                    "contact": "Accounting",
                    "email": "supplier@example.com",
                    "notes": "Documents",
                },
                {"name": "Supplier updated"},
                "name",
                "Supplier updated",
            ),
            (
                "expense-rules",
                CompanyExpenseCategoryRule,
                {
                    "name": "Office expenses",
                    "reference_code": "OFFICE",
                    "default_service_kind": "operational",
                    "default_cost_center": "Admin",
                    "default_vat_treatment": "standard",
                    "requires_document": True,
                    "default_amount": "25.00",
                    "is_active": True,
                    "notes": "Repeated costs",
                },
                {"name": "Office expenses updated"},
                "name",
                "Office expenses updated",
            ),
        ]

        for resource, model, create_payload, update_changes, field_name, expected_value in resources:
            with self.subTest(resource=resource):
                create_response = self.client.post(
                    reverse("api:company_resource_list", args=[resource]),
                    data=json.dumps(create_payload),
                    content_type="application/json",
                )

                self.assertEqual(create_response.status_code, 201, create_response.content)
                item_id = create_response.json()["id"]
                self.assertTrue(model.objects.filter(profile=profile, pk=item_id).exists())

                update_payload = {**create_payload, **update_changes}
                update_response = self.client.patch(
                    reverse("api:company_resource_detail", args=[resource, item_id]),
                    data=json.dumps(update_payload),
                    content_type="application/json",
                )

                self.assertEqual(update_response.status_code, 200, update_response.content)
                item = model.objects.get(profile=profile, pk=item_id)
                self.assertEqual(str(getattr(item, field_name)), expected_value)

    def test_company_record_form_schema_serializes_callable_initials(self):
        CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        self.client.force_login(self.user)

        response = self.client.get(reverse("api:company_resource_form", args=["records"]))

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        fields = {field["name"]: field for field in payload["fields"]}
        self.assertIn("issue_date", fields)
        self.assertNotIn("T", fields["issue_date"]["value"])
        date.fromisoformat(fields["issue_date"]["value"])
        self.assertIs(fields["is_scheduled"]["value"], False)

    def test_company_record_form_accepts_flow_record_type(self):
        CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("api:company_resource_form", args=["records"]),
            {"record_type": "income"},
        )

        self.assertEqual(response.status_code, 200, response.content)
        fields = {field["name"]: field for field in response.json()["fields"]}
        self.assertEqual(fields["record_type"]["value"], "income")

    def test_company_record_resource_list_filters_paginates_and_bulk_updates(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        paid_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Office desk",
            issue_date=date(2026, 7, 10),
            amount_without_vat=Decimal("100.00"),
            vat_amount=Decimal("23.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("123.00"),
            category="Office",
            cost_center="Admin",
            service_kind="operational",
            payment_status="paid",
            accounting_status="to_review",
        )
        unpaid_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Travel hotel",
            issue_date=date(2026, 7, 11),
            amount_without_vat=Decimal("50.00"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("50.00"),
            category="Travel",
            cost_center="Sales",
            service_kind="operational",
            payment_status="unpaid",
            accounting_status="to_review",
        )
        self.client.force_login(self.user)

        list_response = self.client.get(
            reverse("api:company_resource_list", args=["records"]),
            {"payment_status": "paid", "category": "Office", "page": "1"},
        )

        self.assertEqual(list_response.status_code, 200)
        payload = list_response.json()
        self.assertEqual(payload["pagination"]["total"], 1)
        self.assertEqual(payload["items"][0]["id"], paid_record.pk)
        self.assertEqual(payload["filters"][0]["name"], "record_type")
        self.assertTrue(payload["bulkFields"])
        self.assertEqual(payload["summary"], {
            "total": "123.00",
            "incoming": "0.00",
            "outgoing": "123.00",
            "net": "-123.00",
        })

        bulk_response = self.client.post(
            reverse("api:company_resource_bulk", args=["records"]),
            data=json.dumps({
                "item_ids": [str(paid_record.pk), str(unpaid_record.pk)],
                "bulk_payment_status": "paid",
                "bulk_accounting_status": "booked",
            }),
            content_type="application/json",
        )

        self.assertEqual(bulk_response.status_code, 200, bulk_response.content)
        paid_record.refresh_from_db()
        unpaid_record.refresh_from_db()
        self.assertEqual(paid_record.accounting_status, "booked")
        self.assertEqual(unpaid_record.payment_status, "paid")
        self.assertEqual(unpaid_record.accounting_status, "booked")

    def test_company_document_resource_list_filters_and_bulk_updates(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        supplier = CompanyCounterparty.objects.create(profile=profile, kind="supplier", name="Supplier")
        selected_doc = CompanyDocument.objects.create(
            profile=profile,
            uploaded_by=self.user,
            title="Supplier invoice",
            document_type="received_invoice",
            category="Office",
            counterparty=supplier,
            issue_date=date(2026, 7, 9),
            extracted_total=Decimal("12.30"),
            workspace="inbox",
            status="to_review",
            accounting_status="to_review",
        )
        CompanyDocument.objects.create(
            profile=profile,
            uploaded_by=self.user,
            title="Old invoice",
            document_type="received_invoice",
            category="Travel",
            issue_date=date(2026, 6, 1),
            extracted_total=Decimal("8.00"),
            workspace="archive",
            status="to_review",
            accounting_status="to_review",
        )
        self.client.force_login(self.user)

        list_response = self.client.get(
            reverse("api:company_resource_list", args=["documents"]),
            {
                "counterparty": str(supplier.pk),
                "period_start": "2026-07-01",
                "period_end": "2026-07-31",
            },
        )

        self.assertEqual(list_response.status_code, 200)
        payload = list_response.json()
        self.assertEqual(payload["pagination"]["total"], 1)
        self.assertEqual(payload["items"][0]["id"], selected_doc.pk)
        self.assertTrue(any(filter_item["name"] == "period_start" for filter_item in payload["filters"]))

        bulk_response = self.client.post(
            reverse("api:company_resource_bulk", args=["documents"]),
            data=json.dumps({
                "item_ids": [str(selected_doc.pk)],
                "bulk_status": "validated",
                "bulk_workspace": "accounting",
            }),
            content_type="application/json",
        )

        self.assertEqual(bulk_response.status_code, 200, bulk_response.content)
        selected_doc.refresh_from_db()
        self.assertEqual(selected_doc.status, "validated")
        self.assertEqual(selected_doc.workspace, "accounting")

    def test_company_overview_does_not_write_or_synchronize(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Missing document",
            issue_date=date(2026, 7, 15),
            amount_without_vat=Decimal("10.00"),
            total_amount=Decimal("10.00"),
            payment_status="unpaid",
        )
        self.client.force_login(self.user)

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("api:company_overview"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["alerts"]["missingDocumentsCount"], 1)
        self.assertFalse(profile.activities.exists())
        self.assertFalse(profile.tax_obligations.exists())
        self.assertFalse(CompanyFiscalSettings.objects.filter(profile=profile).exists())
        writes = [query["sql"] for query in queries if query["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))]
        self.assertEqual(writes, [])

        activities = self.client.get(reverse("api:company_activities"))
        self.assertEqual(activities.status_code, 200)
        self.assertTrue(profile.activities.filter(activity_type="upload_document", target_id=record.pk).exists())

    def test_company_overview_uses_existing_fiscal_settings(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        CompanyFiscalSettings.objects.create(profile=profile, mileage_rate_per_km=Decimal("0.7500"))
        self.client.force_login(self.user)

        response = self.client.get(reverse("api:company_overview"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["fiscalSettings"]["mileageRatePerKm"], "0.75")

    def test_company_overview_identifies_missing_documents_and_excludes_mileage(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        supplier = CompanyCounterparty.objects.create(profile=profile, kind="supplier", name="Supplier")
        missing_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Office supplies",
            counterparty=supplier,
            issue_date=date(2026, 7, 15),
            amount_without_vat=Decimal("100.00"),
            vat_amount=Decimal("23.00"),
            withholding_amount=Decimal("10.00"),
            total_amount=Decimal("123.00"),
            category="Office",
            payment_status="unpaid",
        )
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Mileage reimbursement",
            issue_date=date(2026, 7, 14),
            amount_without_vat=Decimal("82.80"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("82.80"),
            category="Mileage",
            payment_status="paid",
            calculation_source="mileage",
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("api:company_overview"), {"year": 2026, "month": 7})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        alerts = payload["alerts"]
        self.assertEqual(alerts["missingDocumentsCount"], 1)
        self.assertEqual(alerts["missingDocumentRecords"][0]["id"], missing_record.pk)
        self.assertEqual(alerts["missingDocumentRecords"][0]["description"], "Office supplies")
        self.assertEqual(
            {stat["label"] for stat in payload["stats"]},
            {"Bank balance", "Month income", "Month expenses", "Month result", "Withholding tax"},
        )
        self.assertEqual(payload["stats"][-1]["value"], "10.00")
        self.assertNotIn("cashflowProjection", payload)
        self.assertNotIn("recentDocuments", payload)

    def test_employee_expense_partial_reimbursements_are_tracked_and_protected(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        self.client.force_login(self.user)
        record_data = {
            "record_type": "expense", "description": "Tools", "issue_date": "2026-01-01",
            "category": "Equipment", "amount_without_vat": "100.00", "vat_rate": "0.00",
            "withholding_rate": "0.00", "payment_status": "paid",
            "accounting_status": "to_review", "service_kind": "other", "payer_employee": str(employee.pk),
        }
        response = self.client.post(reverse("api:company_resource_list", args=["records"]), record_data)
        self.assertEqual(response.status_code, 201, response.content)
        expense = profile.financial_records.get(pk=response.json()["id"])
        self.assertEqual(expense.payer_employee_id, employee.pk)
        overview = self.client.get(reverse("api:company_overview")).json()
        self.assertEqual(overview["alerts"]["employeeBalances"][0]["total"], "100.00")
        url = reverse("api:company_expense_reimbursement", args=[expense.pk])
        first = {"amount": "40.00", "payment_date": "2026-01-02", "bank_account": str(account.pk), "request_key": str(uuid.uuid4()), "reference": "TR1"}
        response = self.client.post(url, first)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.client.post(url, first).status_code, 201)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("960.00"))
        self.assertEqual(expense.reimbursements.count(), 1)
        second = {**first, "amount": "61.00", "request_key": str(uuid.uuid4())}
        self.assertEqual(self.client.post(url, second).status_code, 400)
        second["amount"] = "60.00"
        self.assertEqual(self.client.post(url, second).status_code, 201)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("900.00"))
        self.assertEqual(self.client.get(reverse("api:company_overview")).json()["alerts"]["employeeBalances"], [])
        detail = self.client.get(reverse("api:company_resource_detail", args=["records", expense.pk])).json()
        self.assertEqual(detail["reimbursement"]["outstanding"], "0.00")
        self.assertEqual(len(detail["reimbursement"]["payments"]), 2)
        self.assertEqual(detail["audit"][0]["actor"], self.user.username)
        self.assertEqual(profile.financial_records.filter(record_type="expense").count(), 1)
        self.assertEqual(
            self.client.delete(reverse("api:company_resource_detail", args=["records", expense.pk])).status_code, 409,
        )
        changed = {**record_data, "amount_without_vat": "50.00"}
        self.assertEqual(self.client.patch(reverse("api:company_resource_detail", args=["records", expense.pk]), data=json.dumps(changed), content_type="application/json").status_code, 400)
        bulk = {"item_ids": [str(expense.pk)], "bulk_payment_status": "cancelled"}
        self.assertEqual(self.client.post(reverse("api:company_resource_bulk", args=["records"]), data=json.dumps(bulk), content_type="application/json").status_code, 400)
        first_payment = expense.reimbursements.get(request_key=first["request_key"])
        correction_url = reverse("api:company_reimbursement_correction", args=[expense.pk, first_payment.pk])
        self.assertEqual(self.client.post(correction_url, {"reason": ""}).status_code, 400)
        self.assertEqual(self.client.post(correction_url, {"reason": "Entered twice"}).status_code, 201)
        self.assertEqual(self.client.post(correction_url, {"reason": "Entered twice"}).status_code, 201)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("940.00"))
        detail = self.client.get(reverse("api:company_resource_detail", args=["records", expense.pk])).json()
        self.assertEqual(detail["reimbursement"]["outstanding"], "40.00")
        self.assertEqual(next(p for p in detail["reimbursement"]["payments"] if p["id"] == first_payment.pk)["correction"]["reason"], "Entered twice")
        self.assertEqual(self.client.get(reverse("api:company_overview")).json()["alerts"]["employeeBalances"][0]["total"], "40.00")
        correction_record = first_payment.correction.payment_record
        self.assertEqual(self.client.delete(reverse("api:company_resource_detail", args=["records", correction_record.pk])).status_code, 409)
        self.assertEqual(profile.financial_records.filter(record_type="expense").count(), 1)
        self.assertEqual(self.client.delete(reverse("api:delete_profile")).status_code, 204)
        self.assertFalse(CompanyProfile.objects.filter(pk=profile.pk).exists())

    def test_company_dashboard_summary_returns_all_pending_reimbursements_and_partial_income(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        self.client.force_login(self.user)
        for index in range(4):
            CompanyFinancialRecord.objects.create(
                profile=profile,
                created_by=self.user,
                record_type="expense",
                description=f"Despesa {index + 1}",
                issue_date=date(2026, 1, index + 1),
                amount_without_vat=Decimal("25.00"),
                total_amount=Decimal("25.00"),
                category="Despesas",
                payment_status="paid",
                payer_employee=employee,
            )
        partial_income = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="income",
            description="Fatura parcialmente recebida",
            issue_date=date(2026, 1, 10),
            amount_without_vat=Decimal("150.00"),
            total_amount=Decimal("150.00"),
            category="Serviços",
            payment_status="partial",
        )
        service_income = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="income", description="Serviço pendente",
            issue_date=date(2026, 1, 11), total_amount=Decimal("118.08"),
            category="Serviços", payment_status="unpaid", calculation_source="service_receipt",
        )

        payload = self.client.get(reverse("api:company_overview"), {"summary": "1"}).json()

        self.assertEqual(payload["employeeReimbursementTotal"], "100.00")
        self.assertEqual(len(payload["alerts"]["employeeBalances"][0]["expenses"]), 4)
        self.assertEqual(payload["alerts"]["employeeBalances"][0]["total"], "100.00")
        self.assertEqual(
            {record["id"] for record in payload["pendingIncomeRecords"]},
            {partial_income.pk, service_income.pk},
        )

    def test_dashboard_payments_update_balance_cards_and_pending_actions(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        self.client.force_login(self.user)
        income = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="income", description="Income", category="Sales",
            issue_date=date(2024, 12, 1), total_amount=Decimal("100.00"), payment_status="unpaid",
        )
        expense = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Mileage", category="Travel",
            issue_date=date(2024, 12, 1), total_amount=Decimal("60.00"), payment_status="unpaid",
            calculation_source="mileage", is_scheduled=True,
        )
        overview = reverse("api:company_overview")
        summary = self.client.get(overview, {"summary": "1"}).json()
        self.assertIn(expense.pk, [record["id"] for record in summary["pendingPaymentRecords"]])
        before = self.client.get(overview, {"year": 2025, "month": 1}).json()
        self.assertEqual([stat["value"] for stat in before["stats"][1:3]], ["0.00", "0.00"])
        for record in (income, expense):
            response = self.client.post(
                reverse("api:company_income_payment", args=[record.pk]),
                data=json.dumps({"payment_date": "2025-01-15", "bank_account": account.pk}),
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["record"]["paymentStatus"], "paid")
            self.assertFalse(response.json()["record"]["isReconciled"])
            self.assertEqual(self.client.post(
                reverse("api:company_income_payment", args=[record.pk]),
                data=json.dumps({"payment_date": "2025-01-15", "bank_account": account.pk}),
                content_type="application/json",
            ).status_code, 400)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("1040.00"))
        after = self.client.get(overview, {"year": 2025, "month": 1}).json()
        self.assertEqual([stat["value"] for stat in after["stats"][1:3]], ["100.00", "60.00"])
        summary = self.client.get(overview, {"summary": "1"}).json()
        self.assertNotIn(expense.pk, [record["id"] for record in summary["pendingPaymentRecords"]])
        self.assertEqual(summary["employeeReimbursementTotal"], "0.00")

    def test_partial_payment_tracks_remaining_and_reverses_only_recorded_installments(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        other = CompanyBankAccount.objects.create(profile=profile, label="Other", current_balance=Decimal("200.00"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Expense", category="Travel",
            issue_date=date(2025, 1, 1), total_amount=Decimal("100.00"), calculation_source="mileage",
        )
        self.client.force_login(self.user)
        url = reverse("api:company_income_payment", args=[record.pk])
        def pay(**values):
            return self.client.post(url, data=json.dumps({"payment_date": "2025-01-10", "bank_account": account.pk, **values}), content_type="application/json")

        self.assertEqual(pay(partial_payment=True, settlement_amount="30.00").status_code, 200)
        record.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual(record.payment_status, "partial")
        self.assertEqual(account.current_balance, Decimal("970.00"))
        payload = self.client.get(reverse("api:company_overview"), {"summary": "1"}).json()
        pending = next(item for item in payload["pendingPaymentRecords"] if item["id"] == record.pk)
        self.assertEqual(pending["outstandingAmount"], "70.00")
        self.assertEqual(pending["displayAmount"], "70.00")
        child = record.settlement_movements.get(settlement_index=0)
        self.assertEqual(child.total_amount, Decimal("30.00"))
        self.assertEqual(child.payment_status, "paid")
        self.assertFalse(child.balance_managed)
        detail = self.client.get(reverse("api:company_resource_detail", args=["records", record.pk])).json()
        self.assertEqual(detail["settlementSummary"]["original"], "100.00")
        self.assertEqual(detail["settlementSummary"]["remaining"], "70.00")
        self.assertEqual(detail["settlementSummary"]["payments"][0]["id"], child.pk)
        child_detail = self.client.get(reverse("api:company_resource_detail", args=["records", child.pk])).json()
        self.assertEqual(child_detail["settlementSourceUrl"], f"/tracker/company/records/{record.pk}/")
        self.assertEqual(self.client.delete(reverse("api:company_resource_detail", args=["records", child.pk])).status_code, 409)
        self.assertEqual(self.client.get(reverse("api:company_resource_form", args=["records"]), {"repeat": child.pk}).status_code, 400)
        bulk = self.client.post(reverse("api:company_resource_bulk", args=["records"]), data=json.dumps({
            "item_ids": [child.pk], "bulk_accounting_status": "validated",
        }), content_type="application/json")
        self.assertEqual(bulk.status_code, 400)
        listing = self.client.get(reverse("api:company_resource_list", args=["records"])).json()
        self.assertEqual({item["id"]: item["amount"] for item in listing["items"]}, {record.pk: "70.00", child.pk: "30.00"})
        self.assertEqual(listing["summary"]["outgoing"], "100.00")
        self.assertEqual(payload["employeeReimbursementTotal"], "70.00")
        self.assertTrue(pending["canMarkPaid"])
        line = CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2025, 1, 10),
            label="Expense", amount=Decimal("-100.00"), import_fingerprint="partial-expense",
        )
        reconciliation = self.client.post(
            reverse("api:company_bank_reconciliation"),
            data=json.dumps({"action": "match", "line_id": line.pk, "record_id": record.pk}),
            content_type="application/json",
        )
        self.assertEqual(reconciliation.status_code, 400)
        self.assertEqual(pay(partial_payment=True, settlement_amount="71.00").status_code, 400)
        self.assertEqual(pay(bank_account=other.pk).status_code, 400)
        self.assertEqual(pay(payment_date="2025-01-09").status_code, 400)
        self.assertEqual(pay().status_code, 200)
        record.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual(record.payment_status, "paid")
        self.assertEqual(record.balance_amount, Decimal("-100.00"))
        self.assertEqual(len(record.settlement_history), 2)
        self.assertEqual(list(record.settlement_movements.order_by("settlement_index").values_list("total_amount", flat=True)), [Decimal("30.00"), Decimal("70.00")])
        self.assertEqual(record.settlement_remaining, Decimal("0.00"))
        self.assertEqual(account.current_balance, Decimal("900.00"))
        self.assertEqual(self.client.delete(reverse("api:company_resource_detail", args=["records", record.pk])).status_code, 204)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("1000.00"))

    def test_reconciles_installments_individually_without_reposting_balance(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Expense", category="Travel",
            issue_date=date(2025, 1, 1), total_amount=Decimal("100.00"),
        )
        self.client.force_login(self.user)
        pay_url = reverse("api:company_income_payment", args=[record.pk])
        def pay(day, **values):
            return self.client.post(pay_url, data=json.dumps({
                "payment_date": f"2025-01-{day:02d}", "bank_account": account.pk, **values,
            }), content_type="application/json")
        for day in (10, 11):
            self.assertEqual(pay(day, partial_payment=True, settlement_amount="30.00").status_code, 200)
        lines = [
            CompanyBankStatementLine.objects.create(
                profile=profile, bank_account=account, transaction_date=date(2025, 1, day),
                label=f"Payment {day}", amount=amount, import_fingerprint=f"line-{day}",
            )
            for day, amount in ((10, Decimal("-30.00")), (11, Decimal("-30.00")), (12, Decimal("-40.00")))
        ]
        url = reverse("api:company_bank_reconciliation")
        def reconcile(line, action, index=None):
            return self.client.post(url, data=json.dumps({
                "action": action, "line_id": line.pk, "record_id": record.pk,
                "settlement_index": index,
            }), content_type="application/json")
        payload = self.client.get(url).json()
        choices = next(row["candidates"] for row in payload["lineRows"] if row["line"]["id"] == lines[0].pk)
        self.assertEqual({candidate["settlement"]["index"] for candidate in choices}, {0, 1})
        self.assertEqual({candidate["settlement"]["movementId"] for candidate in choices}, set(record.settlement_movements.values_list("pk", flat=True)))
        child = record.settlement_movements.get(settlement_index=0)
        self.assertEqual(self.client.post(url, data=json.dumps({
            "action": "match", "line_id": lines[0].pk, "record_id": child.pk,
        }), content_type="application/json").status_code, 400)
        self.assertEqual(reconcile(lines[0], "match", 0).status_code, 200)
        from api.views import company_record_payload
        self.assertTrue(company_record_payload(child)["isReconciled"])
        record.refresh_from_db()
        self.assertEqual(record.payment_status, "partial")
        self.assertIsNone(record.bank_reconciled_at)
        self.assertEqual(reconcile(lines[1], "match", 0).status_code, 400)
        self.assertEqual(reconcile(lines[1], "match", 1).status_code, 200)
        self.assertEqual(pay(12).status_code, 200)
        self.assertEqual(reconcile(lines[2], "match", 2).status_code, 200)
        record.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual(record.payment_status, "paid")
        self.assertIsNotNone(record.bank_reconciled_at)
        self.assertEqual(account.current_balance, Decimal("900.00"))
        matched = self.client.get(url).json()["matchedLines"]
        self.assertEqual({row["matchedSettlement"]["index"] for row in matched}, {0, 1, 2})
        self.assertEqual(self.client.delete(reverse("api:company_resource_detail", args=["records", record.pk])).status_code, 409)
        self.assertEqual(reconcile(lines[0], "unmatch").status_code, 200)
        record.refresh_from_db()
        lines[0].refresh_from_db()
        account.refresh_from_db()
        self.assertIsNone(record.bank_reconciled_at)
        self.assertIsNone(lines[0].matched_settlement_index)
        self.assertEqual(account.current_balance, Decimal("900.00"))
        self.assertFalse(company_record_payload(child)["isReconciled"])
        self.assertEqual(reconcile(lines[0], "match", 0).status_code, 200)

    def test_existing_settlement_history_is_migrated_without_changing_balance(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("950.00"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, created_by=self.user, record_type="expense", description="Invoice",
            category="General", issue_date=date(2025, 1, 1), total_amount=Decimal("100.00"),
            payment_status="partial", previously_settled_amount=Decimal("20.00"),
            settlement_history=[{"amount": "30.00", "date": "2025-01-10", "bank_account_id": account.pk, "created_by_id": self.user.pk}],
        )
        migration = importlib.import_module("tracker.migrations.0063_populate_settlement_movements")
        migration.create_historical_settlement_movements(apps, connection.schema_editor())
        migration.create_historical_settlement_movements(apps, connection.schema_editor())
        record.refresh_from_db()
        account.refresh_from_db()
        child = record.settlement_movements.get()
        self.assertEqual(record.settlement_remaining, Decimal("50.00"))
        self.assertEqual(child.total_amount, Decimal("30.00"))
        self.assertEqual(child.description, "Parcela 1 - Invoice")
        self.assertEqual(child.created_by_id, self.user.pk)
        self.assertEqual(child.bank_account_id, account.pk)
        self.assertEqual(child.payment_date, date(2025, 1, 10))
        self.assertEqual(account.current_balance, Decimal("950.00"))
        child.total_amount = Decimal("29.00")
        child.save(update_fields=["total_amount"])
        with self.assertRaisesRegex(ValueError, "Existing installment differs"):
            migration.create_historical_settlement_movements(apps, connection.schema_editor())

    def test_settlement_migration_fails_if_description_cannot_be_decrypted(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main")
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Invoice", category="General",
            total_amount=Decimal("100.00"), payment_status="partial",
            settlement_history=[{"amount": "30.00", "date": "2025-01-10", "bank_account_id": account.pk}],
        )
        migration = importlib.import_module("tracker.migrations.0063_populate_settlement_movements")
        with patch.object(migration, "decrypt_str", side_effect=InvalidToken), self.assertRaises(InvalidToken):
            migration.create_historical_settlement_movements(apps, connection.schema_editor())
        self.assertFalse(record.settlement_movements.exists())

    def test_partial_movements_keep_cash_periods_and_invoice_reports_consistent(self):
        from api.project_views import project_summary
        from tracker.fiscal_portugal import company_tax_period_summary

        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        project = Project.objects.create(company_profile=profile, name="Project", budget=Decimal("500.00"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, project=project, record_type="expense", description="Invoice", category="General",
            issue_date=date(2025, 1, 1), amount_without_vat=Decimal("100.00"), vat_amount=Decimal("18.00"),
            total_amount=Decimal("118.00"),
        )
        self.client.force_login(self.user)
        url = reverse("api:company_income_payment", args=[record.pk])
        for day, extra in (("2025-01-10", {"partial_payment": True, "settlement_amount": "100.00"}), ("2025-02-10", {})):
            response = self.client.post(url, data=json.dumps({"payment_date": day, "bank_account": account.pk, **extra}), content_type="application/json")
            self.assertEqual(response.status_code, 200, response.content)
        january = self.client.get(reverse("api:company_overview"), {"year": 2025, "month": 1}).json()
        february = self.client.get(reverse("api:company_overview"), {"year": 2025, "month": 2}).json()
        self.assertEqual(january["stats"][2]["value"], "100.00")
        self.assertEqual(february["stats"][2]["value"], "18.00")
        self.assertEqual(project_summary(project)["spent"], "118.00")
        fiscal = company_tax_period_summary(profile, CompanyFiscalSettings(profile=profile), year=2025, month=1)
        self.assertEqual(fiscal["summary"]["vatInput"], "18.00")
        analysis = self.client.get(reverse("api:company_expense_analysis"), {"start_date": "2025-01-01", "end_date": "2025-12-31"}).json()
        self.assertEqual([row["id"] for row in analysis["rows"]], [record.pk])
        from tracker.views import company_missing_document_records
        self.assertEqual(list(company_missing_document_records(profile).values_list("pk", flat=True)), [record.pk])
        export = self.client.get(reverse("tracker:company_export_monthly", args=[2025, 1]))
        self.assertEqual(export.status_code, 200)
        with zipfile.ZipFile(BytesIO(export.content)) as archive:
            workbook = load_workbook(BytesIO(archive.read("resumo_empresa_2025_01.xlsx")))
        rows = list(workbook.worksheets[1].iter_rows(values_only=True))
        self.assertEqual([row[13] for row in rows[1:]], [record.pk])

    def test_fiscal_summary_uses_payroll_tax_movements_in_due_month_without_duplication(self):
        from api.views import create_company_fiscal_obligations
        from tracker.fiscal_portugal import company_tax_period_summary

        profile = CompanyProfile.objects.create(owner=self.user, display_name="Payroll Co")
        calculation = CompanyPayrollCalculation.objects.create(
            profile=profile,
            payment_kind="salary",
            period_month=date(2026, 11, 1),
            gross_amount=Decimal("322.28"),
            employee_social_security_amount=Decimal("35.45"),
            employer_social_security_amount=Decimal("76.54"),
            withholding_amount=Decimal("0.00"),
            net_payment_amount=Decimal("286.83"),
            total_company_cost=Decimal("398.82"),
            due_date=date(2026, 11, 30),
        )
        CompanyFinancialRecord.objects.create(
            profile=profile,
            record_type="tax",
            description="Segurança Social novembro",
            issue_date=date(2026, 11, 1),
            due_date=date(2026, 12, 20),
            total_amount=Decimal("111.99"),
            category="Segurança Social",
            payment_status="unpaid",
            calculation_source="payroll_social_security",
            calculation_source_id=calculation.pk,
        )
        CompanyFinancialRecord.objects.create(
            profile=profile,
            record_type="tax",
            description="Retenção IRS novembro",
            issue_date=date(2026, 11, 1),
            due_date=date(2026, 12, 20),
            total_amount=Decimal("71.69"),
            category="Retenções",
            payment_status="unpaid",
            calculation_source="payroll_withholding",
            calculation_source_id=calculation.pk,
        )

        november = company_tax_period_summary(profile, CompanyFiscalSettings(profile=profile), year=2026, month=11)
        december = company_tax_period_summary(profile, CompanyFiscalSettings(profile=profile), year=2026, month=12)

        self.assertEqual((november["summary"]["socialSecurityPayable"], november["summary"]["withholdingPayable"]), ("0.00", "0.00"))
        self.assertEqual(december["summary"]["socialSecurityPayable"], "111.99")
        self.assertEqual(december["summary"]["withholdingPayable"], "71.69")
        created = create_company_fiscal_obligations(
            profile,
            CompanyFiscalSettings(profile=profile),
            december,
        )
        self.assertEqual(created, [])
        self.assertFalse(profile.tax_obligations.exists())

    def test_installment_reconciliation_checks_direction_account_and_legacy_balance(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1040.00"))
        other = CompanyBankAccount.objects.create(profile=profile, label="Other", current_balance=Decimal("100.00"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="income", description="Legacy receipt", category="Sales",
            issue_date=date(2024, 1, 1), total_amount=Decimal("100.00"), payment_status="partial",
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("api:company_income_payment", args=[record.pk]), content_type="application/json",
            data=json.dumps({"payment_date": "2025-01-10", "bank_account": account.pk, "partial_payment": True,
                             "remaining_before_payment": "60.00", "settlement_amount": "60.00"}),
        )
        self.assertEqual(response.status_code, 200, response.content)
        url = reverse("api:company_bank_reconciliation")
        for index, (amount, bank) in enumerate(((Decimal("-60.00"), account), (Decimal("60.00"), other), (Decimal("59.00"), account))):
            line = CompanyBankStatementLine.objects.create(
                profile=profile, bank_account=bank, transaction_date=date(2025, 1, 10),
                label="Incorrect", amount=amount, import_fingerprint=f"incorrect-{index}",
            )
            result = self.client.post(url, data=json.dumps({
                "action": "match", "line_id": line.pk, "record_id": record.pk, "settlement_index": 0,
            }), content_type="application/json")
            self.assertEqual(result.status_code, 400)
        line = CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2025, 1, 10),
            label="Correct", amount=Decimal("60.00"), import_fingerprint="correct",
        )
        self.assertEqual(self.client.get(reverse("tracker:company_bank_reconciliation")).status_code, 200)
        response = self.client.post(reverse("tracker:company_bank_reconciliation"), {
            "action": "match", "line_id": line.pk, "record_id": record.pk, "settlement_index": "0",
        })
        self.assertEqual(response.status_code, 302)
        line.refresh_from_db()
        record.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual(line.matched_settlement_index, 0)
        self.assertEqual(line.status, "matched")
        self.assertIsNone(record.bank_reconciled_at)
        self.assertEqual(account.current_balance, Decimal("1100.00"))
        self.client.post(reverse("tracker:company_bank_reconciliation"), {"action": "unmatch", "line_id": line.pk})
        line.refresh_from_db()
        self.assertEqual(line.status, "unmatched")
        self.assertIsNone(line.matched_settlement_index)

    def test_legacy_partial_requires_outstanding_and_only_posts_new_payment(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("960.00"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Legacy", category="General",
            issue_date=date(2025, 1, 1), total_amount=Decimal("100.00"), payment_status="partial",
        )
        self.client.force_login(self.user)
        listing = self.client.get(reverse("api:company_resource_list", args=["records"])).json()
        self.assertEqual(listing["items"][0]["amount"], "")
        self.assertEqual(listing["summary"]["unknownCount"], 1)
        self.assertEqual(listing["summary"]["outgoing"], "0.00")
        url = reverse("api:company_income_payment", args=[record.pk])
        def pay(**values):
            return self.client.post(url, data=json.dumps({"payment_date": "2025-01-10", "bank_account": account.pk, **values}), content_type="application/json")

        self.assertEqual(pay().status_code, 400)
        self.assertEqual(pay(partial_payment=True, remaining_before_payment="60.00", settlement_amount="20.00").status_code, 200)
        self.assertEqual(pay().status_code, 200)
        record.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual(record.previously_settled_amount, Decimal("40.00"))
        self.assertEqual(record.balance_amount, Decimal("-60.00"))
        self.assertEqual(account.current_balance, Decimal("900.00"))

    def test_partial_receipt_and_scheduled_tax_obligation_are_not_paid_twice(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("1000.00"))
        obligation = CompanyTaxObligation.objects.create(
            profile=profile, title="Tax", obligation_type="vat", due_date=date(2025, 1, 31),
            estimated_amount=Decimal("50.00"),
        )
        tax = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="tax", description="Tax", category="Tax", issue_date=date(2025, 1, 1),
            total_amount=Decimal("50.00"), is_scheduled=True, calculation_source="tax_obligation", calculation_source_id=obligation.pk,
        )
        income = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="income", description="Income", category="Sales",
            issue_date=date(2025, 1, 1), total_amount=Decimal("100.00"),
        )
        self.client.force_login(self.user)
        def pay(record, **values):
            return self.client.post(
                reverse("api:company_income_payment", args=[record.pk]),
                data=json.dumps({"payment_date": "2025-01-10", "bank_account": account.pk, **values}),
                content_type="application/json",
            )
        self.assertEqual(pay(income, partial_payment=True, settlement_amount="30.00").status_code, 200)
        self.assertEqual(pay(tax, partial_payment=True, settlement_amount="20.00").status_code, 200)
        duplicate = self.client.post(
            reverse("api:company_tax_obligation_pay", args=[obligation.pk]),
            data=json.dumps({"bank_account": account.pk}), content_type="application/json",
        )
        self.assertEqual(duplicate.status_code, 400)
        obligation.refresh_from_db()
        self.assertNotEqual(obligation.status, "paid")
        self.assertEqual(pay(income).status_code, 200)
        self.assertEqual(pay(tax).status_code, 200)
        obligation.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual(obligation.status, "paid")
        self.assertEqual(account.current_balance, Decimal("1050.00"))

    def test_dashboard_payment_rejects_unauthorized_and_foreign_accounts(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("100.00"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Expense", category="General",
            issue_date=date(2025, 1, 1), total_amount=Decimal("25.00"),
        )
        viewer = CustomUser.objects.create_user(username="payment-viewer", password="password")
        CompanyMembership.objects.create(profile=profile, user=viewer, access_role=CompanyMembership.ROLE_VIEWER, can_manage_records=False)
        url = reverse("api:company_income_payment", args=[record.pk])
        self.client.force_login(viewer)
        data = {"payment_date": "2025-01-10", "bank_account": account.pk}
        self.assertIn(self.client.post(url, data=json.dumps(data), content_type="application/json").status_code, {403, 404})
        foreign_profile = CompanyProfile.objects.create(owner=viewer, display_name="Other company")
        foreign_account = CompanyBankAccount.objects.create(profile=foreign_profile, label="Other", current_balance=Decimal("100.00"))
        self.client.force_login(self.user)
        data["bank_account"] = foreign_account.pk
        self.assertEqual(self.client.post(url, data=json.dumps(data), content_type="application/json").status_code, 400)
        account.refresh_from_db()
        foreign_account.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual((account.current_balance, foreign_account.current_balance, record.payment_status), (Decimal("100.00"), Decimal("100.00"), "unpaid"))

    def test_company_dashboard_includes_unpaid_mileage_debts_without_double_counting_trips(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        vehicle = CompanyVehicle.objects.create(profile=profile, label="Car")
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Mileage for Ana",
            issue_date=date(2026, 12, 31), amount_without_vat=Decimal("145.98"),
            total_amount=Decimal("145.98"), category="Travel",
            payment_status="unpaid", calculation_source="mileage",
        )
        for day in (1, 2):
            CompanyMileageExpense.objects.create(
                profile=profile, employee=employee, vehicle=vehicle, trip_date=date(2026, 12, day),
                purpose="Visit", kilometers=Decimal("10.00"), rate_per_km=Decimal("0.40"),
                total_amount=Decimal("4.00"), financial_record=record,
            )
        self.client.force_login(self.user)
        url = reverse("api:company_overview")
        payload = self.client.get(url, {"summary": "1"}).json()
        self.assertEqual(payload["employeeReimbursementTotal"], "145.98")
        self.assertEqual(len(payload["mileageDebts"]), 1)
        self.assertEqual(payload["mileageDebts"][0]["employee"], "Ana")
        self.assertEqual(payload["mileageDebts"][0]["outstanding"], "145.98")

        record.payment_status = "partial"
        record.save(update_fields=["payment_status"])
        payload = self.client.get(url, {"summary": "1"}).json()
        self.assertEqual(payload["employeeReimbursementTotal"], "0.00")
        self.assertEqual(payload["employeeReimbursementUnknownCount"], 1)
        self.assertIsNone(payload["mileageDebts"][0]["outstanding"])

        record.payment_status = "paid"
        record.save(update_fields=["payment_status"])
        payload = self.client.get(url, {"summary": "1"}).json()
        self.assertEqual(payload["employeeReimbursementTotal"], "0.00")
        self.assertEqual(payload["mileageDebts"], [])

    def test_movement_does_not_require_document_even_with_document_rule(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        rule = CompanyExpenseCategoryRule.objects.create(
            profile=profile,
            name="Despesas com documento recomendado",
            requires_document=True,
            is_active=True,
        )
        self.client.force_login(self.user)

        response = self.client.post(reverse("api:company_resource_list", args=["records"]), {
            "record_type": "expense",
            "description": "Despesa sem anexo",
            "issue_date": "2026-12-01",
            "category_rule": rule.pk,
            "amount_without_vat": "10.00",
            "vat_rate": "0.00",
            "withholding_rate": "0.00",
            "payment_status": "paid",
            "accounting_status": "to_review",
        })

        self.assertEqual(response.status_code, 201, response.content)
        self.assertIsNone(profile.financial_records.get(pk=response.json()["id"]).document_id)

    def test_movement_ignores_empty_optional_file_upload(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        self.client.force_login(self.user)
        response = self.client.post(reverse("api:company_resource_list", args=["records"]), {
            "record_type": "expense",
            "description": "Despesa sem ficheiro",
            "issue_date": "2026-12-01",
            "category": "Despesas",
            "amount_without_vat": "10.00",
            "vat_rate": "0.00",
            "withholding_rate": "0.00",
            "payment_status": "paid",
            "accounting_status": "to_review",
            "document_upload": SimpleUploadedFile("empty.pdf", b"", content_type="application/pdf"),
        })

        self.assertEqual(response.status_code, 201, response.content)
        self.assertIsNone(profile.financial_records.get(pk=response.json()["id"]).document_id)

    def test_category_rule_project_and_cost_center_defaults(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        self.client.force_login(self.user)
        response = self.client.post(reverse("api:company_projects"), {"name": "Clinic", "budget": "0"})
        self.assertEqual(response.status_code, 201, response.content)
        project = Project.objects.get(pk=response.json()["project"]["id"])
        center = CompanyCostCenter.objects.get(project=project)
        self.assertEqual(center.name, "Clinic")
        second = Project.objects.create(company_profile=profile, name="Clinic")
        self.assertNotEqual(second.cost_center.name, center.name)
        data = {
            "name": "Rent", "default_project": str(project.pk), "default_service_kind": "rent",
            "default_vat_treatment": "standard", "is_active": True,
        }
        response = self.client.post(reverse("api:company_resource_list", args=["expense-rules"]), data)
        self.assertEqual(response.status_code, 201, response.content)
        rule = profile.expense_category_rules.get(pk=response.json()["id"])
        record_data = {
            "record_type": "expense", "description": "Rent", "issue_date": "2026-01-01",
            "category_rule": str(rule.pk), "amount_without_vat": "10", "vat_rate": "0.00",
            "withholding_rate": "0.00", "payment_status": "unpaid", "accounting_status": "to_review",
            "service_kind": "other",
        }
        response = self.client.post(reverse("api:company_resource_list", args=["records"]), record_data)
        self.assertEqual(response.status_code, 201, response.content)
        record = profile.financial_records.get(pk=response.json()["id"])
        self.assertEqual(record.project_id, project.pk)
        self.assertEqual(record.cost_center, center.name)
        detail = reverse("api:company_resource_detail", args=["cost-centers", center.pk])
        self.assertEqual(self.client.delete(detail).status_code, 409)
        response = self.client.patch(detail, data=json.dumps({"name": "Renamed"}), content_type="application/json")
        self.assertEqual(response.status_code, 400, response.content)

        other_user = CustomUser.objects.create_user(username="other-company", email="other-company@example.com", password="test-password")
        foreign = CompanyProfile.objects.create(owner=other_user, display_name="Other", nipc="987654321")
        foreign_project = Project.objects.create(company_profile=foreign, name="Private")
        response = self.client.post(reverse("api:company_resource_list", args=["expense-rules"]), {**data, "name": "Invalid", "default_project": foreign_project.pk})
        self.assertEqual(response.status_code, 400)

    def test_category_rule_form_labels_and_choices_are_localized(self):
        CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        self.user.language = "en"
        self.user.save(update_fields=["language"])
        self.client.force_login(self.user)
        response = self.client.get(reverse("api:company_resource_form", args=["expense-rules"]))
        self.assertEqual(response.status_code, 200, response.content)
        fields = {field["name"]: field for field in response.json()["fields"]}
        self.assertEqual(fields["default_project"]["label"], "Default project")
        self.assertEqual(fields["default_cost_center"]["label"], "Default cost center")
        self.assertEqual(next(choice["label"] for choice in fields["default_vat_treatment"]["choices"] if choice["code"] == "standard"), "Standard rate")

    def test_expense_rule_exposes_defaults_and_fills_empty_fields(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        supplier = CompanyCounterparty.objects.create(profile=profile, name="Supplier", kind="supplier")
        project = Project.objects.create(company_profile=profile, name="Office")
        self.client.force_login(self.user)
        rule_data = {
            "name": "Software", "default_description": "Monthly licence", "default_category": "Subscriptions",
            "default_counterparty": str(supplier.pk), "default_project": str(project.pk),
            "default_service_kind": "operational", "default_vat_treatment": "standard",
            "default_vat_rate": "23.00", "default_withholding_rate": "0.00",
            "default_amount": "100.00", "default_payment_method": "Card", "is_active": True,
        }
        response = self.client.post(reverse("api:company_resource_list", args=["expense-rules"]), rule_data)
        self.assertEqual(response.status_code, 201, response.content)
        rule_id = response.json()["id"]
        response = self.client.get(reverse("api:company_resource_form", args=["records"]))
        fields = {field["name"]: field for field in response.json()["fields"]}
        choice = next(choice for choice in fields["category_rule"]["choices"] if choice["code"] == str(rule_id))
        self.assertEqual(choice["defaults"]["description"], "Monthly licence")
        self.assertEqual(choice["defaults"]["counterparty"], str(supplier.pk))
        self.assertEqual(choice["defaults"]["vat_rate"], "23.00")
        record_data = {
            "record_type": "expense", "category_rule": str(rule_id), "issue_date": "2026-01-01",
            "service_kind": "other", "payment_status": "unpaid", "accounting_status": "to_review",
        }
        response = self.client.post(reverse("api:company_resource_list", args=["records"]), record_data)
        self.assertEqual(response.status_code, 201, response.content)
        record = profile.financial_records.get(pk=response.json()["id"])
        self.assertEqual(str(record.description), "Monthly licence")
        self.assertEqual(record.counterparty_id, supplier.pk)
        self.assertEqual(record.project_id, project.pk)
        self.assertEqual(record.category, "Subscriptions")
        self.assertEqual(record.total_amount, Decimal("123.00"))
        self.assertEqual(record.payment_method, "Card")
        response = self.client.post(reverse("api:company_resource_list", args=["records"]), {
            **record_data, "description": "Custom", "category": "Custom category", "vat_rate": "0.00",
        })
        self.assertEqual(response.status_code, 201, response.content)
        record = profile.financial_records.get(pk=response.json()["id"])
        self.assertEqual(str(record.description), "Custom")
        self.assertEqual(record.category, "Custom category")
        self.assertEqual(record.total_amount, Decimal("100.00"))
        response = self.client.post(reverse("api:company_resource_list", args=["records"]), {
            **record_data, "description": "Zero", "amount_without_vat": "0.00", "service_kind": "other",
        })
        self.assertEqual(response.status_code, 201, response.content)
        record = profile.financial_records.get(pk=response.json()["id"])
        self.assertEqual(record.amount_without_vat, Decimal("0.00"))
        self.assertEqual(record.service_kind, "other")
        html = self.client.get(reverse("tracker:company_add_financial_record"))
        self.assertContains(html, "Monthly licence")
        self.assertContains(html, "data-defaults=")

    def test_bank_reconciliation_filters_dates_and_finds_payment_date(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("100"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Invoice", category="Bills",
            issue_date=date(2026, 1, 1), payment_date=date(2026, 3, 10), total_amount=Decimal("10"),
            payment_status="paid", bank_account=account,
        )
        line = CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2026, 3, 10),
            label="Invoice", amount=Decimal("-10"), import_fingerprint="period-test",
        )
        CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2026, 4, 1),
            label="Other", amount=Decimal("-20"), import_fingerprint="period-other",
        )
        self.client.force_login(self.user)
        url = reverse("api:company_bank_reconciliation")
        response = self.client.get(url, {"start": "2026-03-01", "end": "2026-03-31"})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["unmatchedCount"], 1)
        self.assertEqual(response.json()["lineRows"][0]["line"]["id"], line.pk)
        self.assertEqual(response.json()["lineRows"][0]["candidates"][0]["record"]["id"], record.pk)
        self.assertEqual(self.client.get(url, {"start": "2026-04-01", "end": "2026-03-01"}).status_code, 400)
        response = self.client.post(url, data=json.dumps({"action": "match", "line_id": line.pk, "record_id": record.pk}), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.client.post(url, data=json.dumps({"action": "match", "line_id": line.pk, "record_id": record.pk}), content_type="application/json").status_code, 400)

    def test_paid_expense_balance_follows_edits_bulk_and_deletion(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        first = CompanyBankAccount.objects.create(profile=profile, label="First", current_balance=Decimal("1000"))
        second = CompanyBankAccount.objects.create(profile=profile, label="Second", current_balance=Decimal("500"))
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        self.client.force_login(self.user)
        data = {
            "record_type": "expense", "description": "Tools", "issue_date": "2026-01-01",
            "category": "Equipment", "amount_without_vat": "100.00", "vat_rate": "0.00",
            "withholding_rate": "0.00", "payment_status": "paid", "accounting_status": "to_review",
            "service_kind": "other", "bank_account": str(first.pk),
        }
        response = self.client.post(reverse("api:company_resource_list", args=["records"]), data)
        self.assertEqual(response.status_code, 201, response.content)
        pk = response.json()["id"]
        detail = reverse("api:company_resource_detail", args=["records", pk])
        first.refresh_from_db()
        self.assertEqual(first.current_balance, Decimal("900"))

        updated = {**data, "amount_without_vat": "150.00", "bank_account": str(second.pk)}
        response = self.client.patch(detail, data=json.dumps(updated), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.current_balance, Decimal("1000"))
        self.assertEqual(second.current_balance, Decimal("350"))

        bulk = reverse("api:company_resource_bulk", args=["records"])
        for payment_status, expected in [("unpaid", "500"), ("paid", "350"), ("paid", "350")]:
            response = self.client.post(bulk, data=json.dumps({"item_ids": [str(pk)], "bulk_payment_status": payment_status}), content_type="application/json")
            self.assertEqual(response.status_code, 200, response.content)
            second.refresh_from_db()
            self.assertEqual(second.current_balance, Decimal(expected))

        updated.update({"bank_account": "", "payer_employee": str(employee.pk)})
        response = self.client.patch(detail, data=json.dumps(updated), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        second.refresh_from_db()
        self.assertEqual(second.current_balance, Decimal("500"))
        self.assertEqual(self.client.delete(detail).status_code, 204)
        second.refresh_from_db()
        self.assertEqual(second.current_balance, Decimal("500"))

    def test_matching_unpaid_expense_debits_once_and_blocks_edits_until_unmatched(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("100"))
        line = CompanyBankStatementLine.objects.create(
            profile=profile, bank_account=account, transaction_date=date(2026, 1, 2),
            label="Tools", amount=Decimal("-10"), import_fingerprint="expense-test",
        )
        self.client.force_login(self.user)
        data = {
            "record_type": "expense", "description": "Tools", "issue_date": "2026-01-01",
            "category": "Equipment", "amount_without_vat": "10", "vat_rate": "0.00",
            "withholding_rate": "0.00", "payment_status": "unpaid", "accounting_status": "to_review",
            "service_kind": "other", "bank_account": str(account.pk),
        }
        response = self.client.post(reverse("api:company_resource_list", args=["records"]), data)
        self.assertEqual(response.status_code, 201, response.content)
        pk = response.json()["id"]
        url = reverse("api:company_bank_reconciliation")
        response = self.client.post(url, data=json.dumps({"action": "match", "line_id": line.pk, "record_id": pk}), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("90"))
        detail = reverse("api:company_resource_detail", args=["records", pk])
        changed = {**data, "amount_without_vat": "20", "payment_status": "paid"}
        self.assertEqual(self.client.patch(detail, data=json.dumps(changed), content_type="application/json").status_code, 400)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("90"))
        self.assertEqual(profile.financial_records.get(pk=pk).total_amount, Decimal("10"))
        response = self.client.post(url, data=json.dumps({"action": "unmatch", "line_id": line.pk}), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.client.delete(detail).status_code, 204)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("100"))

    def test_scheduled_expense_executes_once_and_reverses_on_delete(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("100"))
        self.client.force_login(self.user)
        data = {
            "record_type": "expense", "description": "Tools", "issue_date": "2026-01-01",
            "category": "Equipment", "amount_without_vat": "10", "vat_rate": "0.00",
            "withholding_rate": "0.00", "payment_status": "paid", "accounting_status": "to_review",
            "service_kind": "other", "bank_account": str(account.pk), "is_scheduled": "true",
        }
        response = self.client.post(reverse("api:company_resource_list", args=["records"]), data)
        self.assertEqual(response.status_code, 201, response.content)
        pk = response.json()["id"]
        record = profile.financial_records.get(pk=pk)
        self.assertEqual(record.payment_status, "unpaid")
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("100"))
        url = reverse("api:company_scheduled_records")
        for expected in [1, 0]:
            response = self.client.post(url, data=json.dumps({"record_ids": [pk]}), content_type="application/json")
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["executedCount"], expected)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("90"))
        self.assertEqual(self.client.delete(reverse("api:company_resource_detail", args=["records", pk])).status_code, 204)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("100"))

    def test_legacy_unpaid_expense_does_not_change_balance_on_bulk_payment(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("100"))
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Legacy", category="Equipment",
            issue_date=date(2026, 1, 1), total_amount=Decimal("10"), payment_status="unpaid", bank_account=account,
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("api:company_resource_bulk", args=["records"]),
            data=json.dumps({"item_ids": [str(record.pk)], "bulk_payment_status": "paid"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        account.refresh_from_db()
        self.assertEqual(account.current_balance, Decimal("100"))

    def test_record_history_keeps_deleted_records_and_identifies_actor(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        self.client.force_login(self.user)
        data = {
            "record_type": "expense", "description": "Tools", "issue_date": "2026-01-01",
            "category": "Equipment", "amount_without_vat": "20.00", "vat_rate": "0.00",
            "withholding_rate": "0.00", "payment_status": "unpaid", "accounting_status": "to_review",
            "service_kind": "other",
        }
        created = self.client.post(reverse("api:company_resource_list", args=["records"]), data)
        self.assertEqual(created.status_code, 201, created.content)
        pk = created.json()["id"]
        response = self.client.delete(reverse("api:company_resource_detail", args=["records", pk]))
        self.assertEqual(response.status_code, 204, response.content)
        events = self.client.get(reverse("api:company_record_history")).json()["events"]
        self.assertEqual([event["action"] for event in events], ["deleted", "created"])
        self.assertTrue(all(event["actor"] == self.user.username for event in events))
        self.assertEqual(events[0]["snapshot"]["description"], "Tools")
        self.assertFalse(profile.financial_records.filter(pk=pk).exists())

    def test_record_history_tracks_linked_document_changes(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        document = CompanyDocument.objects.create(profile=profile, title="Receipt", document_type="receipt")
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Tools", category="Tools",
            total_amount=Decimal("10.00"), payment_status="paid", document=document,
        )
        document.file = "company_documents/proof.pdf"
        document.save(update_fields=["file"])
        event = profile.record_audit.filter(record_id=record.pk, action="document").first()
        self.assertIsNotNone(event)
        self.assertEqual(json.loads(event.snapshot)["document_file"], "company_documents/proof.pdf")

    def test_employee_payer_rejects_other_company_and_company_account(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        other_user = CustomUser.objects.create_user(username="other-payer", email="other-payer@example.com", password="test-pass")
        other_profile = CompanyProfile.objects.create(owner=other_user, display_name="Other", nipc="987654321")
        foreign_employee = CompanyEmployee.objects.create(profile=other_profile, name="Other")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main")
        self.client.force_login(self.user)
        data = {
            "record_type": "expense", "description": "Tools", "issue_date": "2026-01-01",
            "category": "Equipment", "amount_without_vat": "100.00", "vat_rate": "0.00",
            "withholding_rate": "0.00", "payment_status": "paid", "accounting_status": "to_review",
            "service_kind": "other", "payer_employee": str(foreign_employee.pk),
        }
        url = reverse("api:company_resource_list", args=["records"])
        self.assertEqual(self.client.post(url, data).status_code, 400)
        data.update(payer_employee=str(employee.pk), bank_account=str(account.pk))
        self.assertEqual(self.client.post(url, data).status_code, 400)
        self.assertFalse(profile.financial_records.exists())

    def test_receipt_scan_records_employee_and_rejects_invalid_payer(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="987654321")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        account = CompanyBankAccount.objects.create(profile=profile, label="Main")
        self.client.force_login(self.user)
        qr = "A:123456789*B:987654321*F:20260706*G:FT 1/1*I7:10.00*N:2.30*O:12.30*S:TB;;12.30"
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            def payload():
                return {"qr_payload": qr, "receipt_photo": SimpleUploadedFile("receipt.jpg", b"receipt", content_type="image/jpeg")}
            form = self.client.get(reverse("api:company_resource_form", args=["records"]))
            self.assertEqual(form.status_code, 200)
            form_fields = {field["name"]: field for field in form.json()["fields"]}
            self.assertIn(str(account.pk), [choice["code"] for choice in form_fields["bank_account"]["choices"]])
            self.assertIn(str(employee.pk), [choice["code"] for choice in form_fields["payer_employee"]["choices"]])
            invalid = {**payload(), "payer_employee": str(employee.pk), "bank_account": str(account.pk)}
            self.assertEqual(self.client.post(reverse("api:company_receipt_scan"), invalid).status_code, 400)
            response = self.client.post(reverse("api:company_receipt_scan"), {**payload(), "payer_employee": str(employee.pk)})
            self.assertEqual(response.status_code, 201, response.content)
            record = profile.financial_records.get(pk=response.json()["record"]["id"])
            self.assertEqual(record.payer_employee_id, employee.pk)
            self.assertEqual(record.total_amount, Decimal("12.30"))
            self.assertEqual(self.client.get(reverse("api:company_overview")).json()["alerts"]["employeeBalances"][0]["total"], "12.30")
            second = {**payload(), "qr_payload": qr.replace("FT 1/1", "FT 1/2"), "bank_account": str(account.pk)}
            response = self.client.post(reverse("api:company_receipt_scan"), second)
            self.assertEqual(response.status_code, 201, response.content)
            account.refresh_from_db()
            self.assertEqual(account.current_balance, Decimal("-12.30"))
            invalid_link = self.client.post(
                reverse("api:company_receipt_scan"),
                {"qr_payload": qr.replace("FT 1/1", "FT 1/3"), "source_url": "javascript:alert(1)"},
            )
            self.assertEqual(invalid_link.status_code, 400)
            linked = self.client.post(
                reverse("api:company_receipt_scan"),
                {"qr_payload": qr.replace("FT 1/1", "FT 1/3"), "source_url": "https://example.com/invoice.pdf"},
            )
            self.assertEqual(linked.status_code, 201, linked.content)
            linked_document = CompanyDocument.objects.get(pk=linked.json()["document"]["id"])
            self.assertEqual(linked_document.source_url, "https://example.com/invoice.pdf")
            self.assertEqual(linked.json()["document"]["sourceUrl"], linked_document.source_url)
            detail = self.client.get(reverse("api:company_resource_detail", args=["records", linked.json()["record"]["id"]])).json()
            self.assertNotIn("missingDocumentUrl", detail)
            self.assertEqual(detail["attachedDocument"]["externalUrl"], linked_document.source_url)
            self.assertEqual(self.client.get(reverse("api:company_overview")).json()["alerts"]["missingDocumentsCount"], 0)

    def test_receipt_scan_payer_options_follow_active_company(self):
        first = CompanyProfile.objects.create(owner=self.user, display_name="First")
        second = CompanyProfile.objects.create(owner=self.user, display_name="Second")
        first_account = CompanyBankAccount.objects.create(profile=first, label="First account")
        another_account = CompanyBankAccount.objects.create(profile=first, label="Cash")
        second_account = CompanyBankAccount.objects.create(profile=second, label="Second account")
        first_employee = CompanyEmployee.objects.create(profile=first, name="Ana")
        another_employee = CompanyEmployee.objects.create(profile=first, name="Bruno")
        second_employee = CompanyEmployee.objects.create(profile=second, name="Rui")
        self.client.force_login(self.user)
        url = reverse("api:company_receipt_scan")
        session = self.client.session
        session["active_company_id"] = first.pk
        session.save()
        options = self.client.get(url).json()
        self.assertCountEqual(options["accounts"], [
            {"code": str(first_account.pk), "label": "First account"},
            {"code": str(another_account.pk), "label": "Cash"},
        ])
        self.assertCountEqual(options["employees"], [
            {"code": str(first_employee.pk), "label": "Ana"},
            {"code": str(another_employee.pk), "label": "Bruno"},
        ])
        session = self.client.session
        session["active_company_id"] = second.pk
        session.save()
        options = self.client.get(url).json()
        self.assertEqual(options["accounts"], [{"code": str(second_account.pk), "label": "Second account"}])
        self.assertEqual(options["employees"], [{"code": str(second_employee.pk), "label": "Rui"}])
        response = self.client.post(url, {
            "qr_payload": "A:123456789*F:20260706*G:FT 1/1*I7:10.00*N:2.30*O:12.30",
            "source_url": "https://example.com/invoice.pdf",
            "payer_employee": str(first_employee.pk),
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(second.financial_records.exists())

    def test_reimbursement_permissions_and_foreign_accounts_are_enforced(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Company", nipc="123456789")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana")
        record = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Tools", category="Tools",
            total_amount=Decimal("100.00"), payer_employee=employee, payment_status="paid",
        )
        member = CustomUser.objects.create_user(username="limited", email="limited@example.com", password="test-pass")
        CompanyMembership.objects.create(profile=profile, user=member, access_role=CompanyMembership.ROLE_EMPLOYEE, can_manage_records=False)
        foreign_owner = CustomUser.objects.create_user(username="foreign-owner", email="foreign@example.com", password="test-pass")
        foreign_profile = CompanyProfile.objects.create(owner=foreign_owner, display_name="Other", nipc="987654321")
        foreign_account = CompanyBankAccount.objects.create(profile=foreign_profile, label="Other account")
        data = {"amount": "10.00", "payment_date": "2026-01-02", "bank_account": foreign_account.pk, "request_key": str(uuid.uuid4())}
        self.client.force_login(self.user)
        url = reverse("api:company_expense_reimbursement", args=[record.pk])
        self.assertEqual(self.client.post(url, data).status_code, 400)
        self.client.force_login(member)
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.assertEqual(self.client.get(reverse("api:company_record_history")).status_code, 404)
        self.assertEqual(self.client.get(reverse("api:company_overview")).json()["alerts"]["employeeBalances"], [])
        self.assertFalse(record.reimbursements.exists())

    def test_missing_supporting_file_alert_and_activity_follow_document_changes(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        document = CompanyDocument.objects.create(
            profile=profile, title="Receipt", document_type="receipt",
        )
        record = CompanyFinancialRecord.objects.create(
            profile=profile, created_by=self.user, record_type="expense",
            description="Supplies", amount_without_vat=Decimal("10.00"),
            total_amount=Decimal("10.00"), category="Office",
            payment_status="paid", document=document,
        )
        cancelled = CompanyFinancialRecord.objects.create(
            profile=profile, record_type="expense", description="Cancelled",
            total_amount=Decimal("10.00"), category="Office", payment_status="cancelled",
        )
        self.client.force_login(self.user)
        overview_url = reverse("api:company_overview")
        activities_url = reverse("api:company_activities")
        detail_url = reverse("api:company_resource_detail", args=["records", record.pk])

        payload = self.client.get(overview_url).json()["alerts"]
        self.assertEqual(payload["missingDocumentsCount"], 1)
        self.assertEqual(payload["missingDocumentRecords"][0]["id"], record.pk)
        self.assertEqual(
            payload["missingDocumentRecords"][0]["addDocumentUrl"],
            f"/tracker/company/documents/{document.pk}/edit/",
        )
        self.assertEqual(
            self.client.get(detail_url).json()["missingDocumentUrl"],
            f"/tracker/company/documents/{document.pk}/edit/",
        )
        self.assertEqual(self.client.get(activities_url).status_code, 200)
        activity = CompanyActivity.objects.get(profile=profile, dedupe_key=f"missing-document:record:{record.pk}")
        self.assertEqual(activity.status, "open")
        self.assertFalse(CompanyActivity.objects.filter(profile=profile, target_id=cancelled.pk, activity_type="upload_document").exists())

        document.file = "company_documents/receipt.pdf"
        document.save(update_fields=["file"])
        self.assertEqual(self.client.get(overview_url).json()["alerts"]["missingDocumentsCount"], 0)
        self.assertNotIn("missingDocumentUrl", self.client.get(detail_url).json())
        self.assertEqual(self.client.get(activities_url).status_code, 200)
        activity.refresh_from_db()
        self.assertEqual(activity.status, "done")
        self.assertIsNotNone(activity.completed_at)

        document.file = ""
        document.save(update_fields=["file"])
        self.assertEqual(self.client.get(overview_url).json()["alerts"]["missingDocumentsCount"], 1)
        self.assertEqual(self.client.get(activities_url).status_code, 200)
        activity.refresh_from_db()
        self.assertEqual(activity.status, "open")
        self.assertIsNone(activity.completed_at)

        document.source_url = "https://example.com/receipt.pdf"
        document.save(update_fields=["source_url"])
        self.assertEqual(self.client.get(overview_url).json()["alerts"]["missingDocumentsCount"], 0)
        detail = self.client.get(detail_url).json()
        self.assertNotIn("missingDocumentUrl", detail)
        self.assertEqual(detail["attachedDocument"]["externalUrl"], document.source_url)
        self.assertEqual(detail["attachedDocument"]["url"], f"/tracker/company/documents/{document.pk}/")
        self.assertEqual(detail["attachedDocument"]["downloadUrl"], "")
        self.assertEqual(self.client.get(activities_url).status_code, 200)
        activity.refresh_from_db()
        self.assertEqual(activity.status, "done")
        legacy_detail = self.client.get(reverse("tracker:company_record_detail", args=[record.pk]))
        self.assertContains(legacy_detail, 'href="https://example.com/receipt.pdf"')

        document.source_url = ""
        document.save(update_fields=["source_url"])
        self.assertEqual(self.client.get(overview_url).json()["alerts"]["missingDocumentsCount"], 1)
        self.assertEqual(self.client.get(activities_url).status_code, 200)
        activity.refresh_from_db()
        self.assertEqual(activity.status, "open")

    def test_updating_record_without_document_field_preserves_existing_attachment(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        document = CompanyDocument.objects.create(
            profile=profile,
            title="Receipt",
            file="company_documents/receipt.pdf",
            document_type="receipt",
        )
        record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Supplies",
            amount_without_vat=Decimal("10.00"),
            total_amount=Decimal("10.00"),
            category="Office",
            payment_status="paid",
            document=document,
        )
        self.client.force_login(self.user)
        url = reverse("api:company_resource_detail", args=["records", record.pk])
        fields = self.client.get(url).json()["fields"]
        data = {
            field["name"]: field["value"]
            for field in fields
            if field["name"] != "document"
        }
        data.update({
            "record_type": "expense",
            "description": "Supplies",
            "issue_date": date.today().isoformat(),
            "category": "Office",
            "payment_status": "paid",
            "accounting_status": "to_review",
        })

        response = self.client.patch(url, data, content_type="application/json")

        self.assertEqual(response.status_code, 200, response.content)
        record.refresh_from_db()
        document.refresh_from_db()
        self.assertEqual(record.document_id, document.pk)
        self.assertEqual(document.file.name, "company_documents/receipt.pdf")

        data["document"] = ""
        response = self.client.patch(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        record.refresh_from_db()
        self.assertIsNone(record.document_id)

    def test_company_document_form_lists_missing_records_individually(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        missing_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Supplier invoice",
            issue_date=date(2026, 7, 15),
            amount_without_vat=Decimal("10.00"),
            vat_amount=Decimal("2.30"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("12.30"),
            category="Office",
            payment_status="unpaid",
        )
        mileage_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Mileage reimbursement",
            issue_date=date(2026, 7, 14),
            amount_without_vat=Decimal("82.80"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("82.80"),
            category="Mileage",
            payment_status="paid",
            calculation_source="mileage",
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("api:company_resource_form", args=["documents"]),
            {"record": str(missing_record.pk)},
        )

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertEqual(payload["selectedMissingRecordId"], missing_record.pk)
        self.assertEqual([record["id"] for record in payload["missingDocumentRecords"]], [missing_record.pk])
        link_field = next(field for field in payload["fields"] if field["name"] == "link_record_id")
        choice_codes = {choice["code"] for choice in link_field["choices"]}
        self.assertIn(str(missing_record.pk), choice_codes)
        self.assertNotIn(str(mileage_record.pk), choice_codes)

    def test_company_document_create_links_missing_record_and_rejects_mileage(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        missing_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Supplier invoice",
            issue_date=date(2026, 7, 15),
            amount_without_vat=Decimal("10.00"),
            vat_amount=Decimal("2.30"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("12.30"),
            category="Office",
            payment_status="unpaid",
        )
        mileage_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Mileage reimbursement",
            issue_date=date(2026, 7, 14),
            amount_without_vat=Decimal("82.80"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("82.80"),
            category="Mileage",
            payment_status="paid",
            calculation_source="mileage",
        )
        self.client.force_login(self.user)

        rejected_response = self.client.post(
            reverse("api:company_resource_list", args=["documents"]),
            data={
                "link_record_id": str(mileage_record.pk),
                "title": "Mileage proof",
                "document_type": "receipt",
                "extracted_total": "82.80",
                "status": "to_review",
                "accounting_status": "to_review",
            },
        )

        self.assertEqual(rejected_response.status_code, 400)
        self.assertFalse(CompanyDocument.objects.filter(profile=profile, title="Mileage proof").exists())

        created_response = self.client.post(
            reverse("api:company_resource_list", args=["documents"]),
            data={
                "link_record_id": str(missing_record.pk),
                "title": "Supplier invoice",
                "source_url": "https://example.test/invoice.pdf",
                "document_type": "received_invoice",
                "extracted_total": "12.30",
                "status": "to_review",
                "accounting_status": "to_review",
            },
        )

        self.assertEqual(created_response.status_code, 201, created_response.content)
        missing_record.refresh_from_db()
        self.assertIsNotNone(missing_record.document_id)
        self.assertEqual(missing_record.document.title, "Supplier invoice")

    def test_company_document_link_resolves_amount_discrepancy(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Supplier invoice",
            issue_date=date(2026, 7, 15),
            amount_without_vat=Decimal("0.00"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("0.00"),
            category="Office",
            payment_status="unpaid",
        )
        document = CompanyDocument.objects.create(
            profile=profile,
            title="Supplier invoice",
            document_type="received_invoice",
            extracted_total=Decimal("112.30"),
            extracted_base_amount=Decimal("100.00"),
            extracted_vat_amount=Decimal("23.00"),
            extracted_withholding_amount=Decimal("10.70"),
        )
        self.client.force_login(self.user)
        url = reverse("api:company_document_link", args=[document.pk])

        unresolved = self.client.post(
            url,
            {"record_id": str(record.pk)},
            content_type="application/json",
        )
        self.assertEqual(unresolved.status_code, 400)
        record.refresh_from_db()
        self.assertIsNone(record.document_id)

        resolved = self.client.post(
            url,
            {
                "record_id": str(record.pk),
                "document_amount_resolution": "replace",
            },
            content_type="application/json",
        )
        self.assertEqual(resolved.status_code, 200, resolved.content)
        record.refresh_from_db()
        self.assertEqual(record.document_id, document.pk)
        self.assertEqual(record.amount_without_vat, Decimal("100.00"))
        self.assertEqual(record.vat_amount, Decimal("23.00"))
        self.assertEqual(record.withholding_amount, Decimal("10.70"))
        self.assertEqual(record.total_amount, Decimal("101.60"))

    def test_company_document_create_requires_note_to_keep_movement_amount(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Supplier invoice",
            issue_date=date(2026, 7, 15),
            amount_without_vat=Decimal("100.00"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("100.00"),
            category="Office",
        )
        self.client.force_login(self.user)
        url = reverse("api:company_resource_list", args=["documents"])
        payload = {
            "link_record_id": str(record.pk),
            "title": "Different invoice",
            "source_url": "https://example.test/different-invoice.pdf",
            "document_type": "received_invoice",
            "extracted_total": "120.00",
            "status": "to_review",
            "accounting_status": "to_review",
            "document_amount_resolution": "keep",
        }

        rejected = self.client.post(url, payload)
        self.assertEqual(rejected.status_code, 400)
        self.assertFalse(CompanyDocument.objects.filter(profile=profile, title="Different invoice").exists())

        payload["document_discrepancy_note"] = "Valor acordado em contrato"
        accepted = self.client.post(url, payload)
        self.assertEqual(accepted.status_code, 201, accepted.content)
        record.refresh_from_db()
        self.assertEqual(record.total_amount, Decimal("100.00"))
        self.assertIn("Valor acordado em contrato", str(record.notes))

        zero_record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Unknown invoice",
            issue_date=date(2026, 7, 16),
            amount_without_vat=Decimal("0.00"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("0.00"),
            category="Office",
        )
        replaced = self.client.post(url, {
            "link_record_id": str(zero_record.pk),
            "title": "Imported invoice",
            "source_url": "https://example.test/imported-invoice.pdf",
            "document_type": "received_invoice",
            "extracted_base_amount": "50.00",
            "extracted_vat_amount": "11.50",
            "extracted_withholding_amount": "2.00",
            "extracted_total": "61.50",
            "status": "to_review",
            "accounting_status": "to_review",
            "document_amount_resolution": "replace",
        })
        self.assertEqual(replaced.status_code, 201, replaced.content)
        zero_record.refresh_from_db()
        self.assertEqual(zero_record.amount_without_vat, Decimal("50.00"))
        self.assertEqual(zero_record.vat_amount, Decimal("11.50"))
        self.assertEqual(zero_record.withholding_amount, Decimal("2.00"))
        self.assertEqual(zero_record.total_amount, Decimal("59.50"))

    def test_company_expense_analysis_filters_and_saved_views(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        supplier = CompanyCounterparty.objects.create(
            profile=profile,
            kind="supplier",
            name="Supplier",
        )
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="income",
            description="Client invoice",
            counterparty=supplier,
            issue_date=date(2026, 7, 1),
            amount_without_vat=Decimal("1000.00"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("1000.00"),
            category="Sales",
        )
        included = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Office supplies",
            counterparty=supplier,
            issue_date=date(2026, 7, 2),
            amount_without_vat=Decimal("100.00"),
            vat_amount=Decimal("23.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("123.00"),
            category="Office",
            service_kind="operational",
            payment_status="paid",
        )
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Travel",
            issue_date=date(2026, 7, 3),
            amount_without_vat=Decimal("50.00"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("50.00"),
            category="Travel",
            service_kind="operational",
            payment_status="paid",
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("api:company_expense_analysis"),
            {
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "category": "Office",
                "excluded_ids": str(included.pk),
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(len(payload["rows"]), 1)
        self.assertTrue(payload["rows"][0]["excluded"])
        self.assertEqual(payload["summary"]["count"], 0)
        self.assertEqual(payload["summary"]["excluded_count"], 1)
        self.assertEqual(payload["summary"]["excluded_total"], "123.00 €")
        self.assertIn({"value": "Office", "label": "Office"}, payload["choices"]["categories"])

        save_response = self.client.post(
            reverse("api:company_expense_analysis"),
            data=json.dumps({
                "saved_view_name": "Office review",
                "date_range_mode": "custom",
                "is_default": True,
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "category": ["Office"],
            }),
            content_type="application/json",
        )

        self.assertEqual(save_response.status_code, 201)
        saved_view = CompanySavedView.objects.get(profile=profile, name="Office review")
        self.assertTrue(saved_view.is_default)
        self.assertEqual(saved_view.query_params["category"], ["Office"])

        default_response = self.client.get(reverse("api:company_expense_analysis"))

        self.assertEqual(default_response.status_code, 200)
        self.assertEqual(default_response.json()["filters"]["loadedSavedViewId"], str(saved_view.pk))
        self.assertEqual(default_response.json()["filters"]["categories"], ["Office"])

        delete_response = self.client.delete(reverse("api:company_expense_analysis_saved_view", args=[saved_view.pk]))

        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(CompanySavedView.objects.filter(pk=saved_view.pk).exists())

    def test_company_mileage_calculator_records_trip_without_financial_record(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        employee = CompanyEmployee.objects.create(profile=profile, name="Worker", is_active=True)
        vehicle = CompanyVehicle.objects.create(
            profile=profile,
            label="Car",
            default_rate_per_km=Decimal("0.4200"),
            is_active=True,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_mileage_calculator"),
            data=json.dumps({
                "employee": str(employee.pk),
                "vehicle": str(vehicle.pk),
                "trip_date": "2026-07-14",
                "origin": "Lisbon",
                "destination": "Porto",
                "purpose": "Client visit",
                "kilometers": "100.00",
                "rate_per_km": "0.4200",
                "notes": "Round trip",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["mileage"]["totalAmount"], "42.00")
        self.assertIsNone(response.json()["record"])
        mileage = CompanyMileageExpense.objects.get(profile=profile)
        self.assertEqual(mileage.total_amount, Decimal("42.00"))
        self.assertIsNone(mileage.financial_record)
        self.assertFalse(CompanyFinancialRecord.objects.filter(
            profile=profile,
            calculation_source="mileage",
        ).exists())

    def test_company_mileage_calculator_creates_return_trip(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Mileage Co", nipc="123456789")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana", is_active=True)
        vehicle = CompanyVehicle.objects.create(profile=profile, label="Car", is_active=True)
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_mileage_calculator"),
            data=json.dumps({
                "employee": str(employee.pk),
                "vehicle": str(vehicle.pk),
                "trip_date": "2026-07-14",
                "origin": "Lisboa",
                "destination": "Porto",
                "purpose": "Reunião",
                "kilometers": "100.00",
                "rate_per_km": "0.4000",
                "notes": "",
                "return_trip": True,
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        trips = list(profile.mileage_expenses.order_by("id"))
        self.assertEqual(len(trips), 2)
        outbound, returning = trips
        self.assertEqual((outbound.origin, outbound.destination), ("Lisboa", "Porto"))
        self.assertEqual((returning.destination, returning.purpose), ("Lisboa", "Reunião - regresso"))
        self.assertEqual(returning.kilometers, outbound.kilometers)

    def test_company_mileage_trip_can_be_edited_until_reimbursement(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Mileage Co", nipc="123456789")
        employee = CompanyEmployee.objects.create(profile=profile, name="Ana", is_active=True)
        vehicle = CompanyVehicle.objects.create(profile=profile, label="Car", is_active=True)
        mileage = CompanyMileageExpense.objects.create(
            profile=profile, employee=employee, vehicle=vehicle, trip_date=date(2026, 7, 14),
            origin="Lisboa", destination="Porto", purpose="Reunião",
            kilometers=Decimal("100.00"), rate_per_km=Decimal("0.4000"), total_amount=Decimal("40.00"),
        )
        self.client.force_login(self.user)

        response = self.client.patch(
            reverse("api:company_mileage_detail", args=[mileage.pk]),
            data=json.dumps({
                "employee": str(employee.pk),
                "vehicle": str(vehicle.pk),
                "trip_date": "2026-07-14",
                "origin": "Lisboa",
                "destination": "Coimbra",
                "purpose": "Formação",
                "kilometers": "50.00",
                "rate_per_km": "0.5000",
                "notes": "",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200, response.content)
        mileage.refresh_from_db()
        self.assertEqual((mileage.destination, mileage.purpose, mileage.total_amount), ("Coimbra", "Formação", Decimal("25.00")))

        edit_response = self.client.get(
            reverse("api:company_mileage_calculator"),
            {"edit": mileage.pk},
        )
        self.assertEqual(edit_response.status_code, 200, edit_response.content)
        self.assertEqual(edit_response.json()["editingMileage"]["id"], mileage.pk)
        self.assertEqual(edit_response.json()["trips"][0]["id"], mileage.pk)
        self.assertTrue(edit_response.json()["trips"][0]["canEdit"])

        reimbursement = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Reembolso",
            issue_date=date(2026, 7, 31),
            amount_without_vat=Decimal("25.00"),
            vat_amount=Decimal("0.00"),
            total_amount=Decimal("25.00"),
            calculation_source="mileage",
            payment_status="unpaid",
        )
        mileage.financial_record = reimbursement
        mileage.save(update_fields=["financial_record"])

        blocked_response = self.client.patch(
            reverse("api:company_mileage_detail", args=[mileage.pk]),
            data=json.dumps({
                "employee": str(employee.pk),
                "vehicle": str(vehicle.pk),
                "trip_date": "2026-07-14",
                "origin": "Lisboa",
                "destination": "Aveiro",
                "purpose": "Formação",
                "kilometers": "50.00",
                "rate_per_km": "0.5000",
                "notes": "",
            }),
            content_type="application/json",
        )
        self.assertEqual(blocked_response.status_code, 409, blocked_response.content)

    def test_monthly_mileage_generation_creates_unpaid_reimbursement_once(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        employee = CompanyEmployee.objects.create(
            profile=profile,
            name="Worker",
            nif="123456789",
            is_active=True,
        )
        vehicle = CompanyVehicle.objects.create(profile=profile, label="Car", is_active=True)
        mileage = CompanyMileageExpense.objects.create(
            profile=profile,
            employee=employee,
            vehicle=vehicle,
            trip_date=date(2026, 7, 14),
            origin="Lisbon",
            destination="Porto",
            purpose="Client visit",
            kilometers=Decimal("100.00"),
            rate_per_km=Decimal("0.4200"),
            total_amount=Decimal("42.00"),
        )
        other_vehicle = CompanyVehicle.objects.create(profile=profile, label="Van", is_active=True)
        other_mileage = CompanyMileageExpense.objects.create(
            profile=profile,
            employee=employee,
            vehicle=other_vehicle,
            trip_date=date(2026, 7, 18),
            origin="Porto",
            destination="Braga",
            purpose="Client visit",
            kilometers=Decimal("15.00"),
            rate_per_km=Decimal("0.4000"),
            total_amount=Decimal("6.00"),
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_mileage_generate"),
            data=json.dumps({"year": 2026, "month": 7}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["createdCount"], 1)
        record = CompanyFinancialRecord.objects.get(
            profile=profile,
            calculation_source="mileage",
        )
        self.assertEqual(record.total_amount, Decimal("48.00"))
        self.assertEqual(record.payment_status, "unpaid")
        self.assertIsNone(record.payment_date)
        self.assertFalse(record.is_scheduled)
        mileage.refresh_from_db()
        other_mileage.refresh_from_db()
        self.assertEqual(mileage.financial_record_id, record.pk)
        self.assertEqual(other_mileage.financial_record_id, record.pk)

        repeated_response = self.client.post(
            reverse("api:company_mileage_generate"),
            data=json.dumps({"year": 2026, "month": 7}),
            content_type="application/json",
        )

        self.assertEqual(repeated_response.status_code, 200)
        self.assertEqual(repeated_response.json()["createdCount"], 0)
        self.assertEqual(
            CompanyFinancialRecord.objects.filter(
                profile=profile,
                calculation_source="mileage",
            ).count(),
            1,
        )
        bank_account.refresh_from_db()
        self.assertEqual(bank_account.current_balance, balance_after_payment)

    def test_monthly_mileage_generation_requires_payroll_permission(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company")
        viewer = CustomUser.objects.create_user(
            username="companyviewer",
            email="viewer@example.com",
            password="StrongPass123!",
        )
        CompanyMembership.objects.create(
            profile=profile,
            user=viewer,
            access_role=CompanyMembership.ROLE_VIEWER,
            can_manage_records=True,
            can_view_reports=True,
            can_manage_payroll=False,
        )
        self.client.force_login(viewer)

        response = self.client.post(
            reverse("api:company_mileage_generate"),
            data=json.dumps({"year": 2026, "month": 7}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 404)

    def test_company_payroll_calculator_saves_and_schedules_records(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        employee = CompanyEmployee.objects.create(profile=profile, name="Worker", is_active=True)
        bank_account = CompanyBankAccount.objects.create(profile=profile, label="Main")
        self.client.force_login(self.user)

        form_response = self.client.get(reverse("api:company_payroll_calculator"))

        self.assertEqual(form_response.status_code, 200)
        field_by_name = {field["name"]: field for field in form_response.json()["fields"]}
        self.assertIn("gross_amount", field_by_name)
        self.assertTrue(field_by_name["create_scheduled_records"]["value"])

        response = self.client.post(
            reverse("api:company_payroll_calculator"),
            data=json.dumps({
                "employee": str(employee.pk),
                "payment_kind": "salary",
                "period_month": "2026-07-01",
                "gross_amount": "1000.00",
                "taxable_allowances": "100.00",
                "non_taxable_allowances": "50.00",
                "subject_to_social_security": True,
                "employee_social_security_rate": "11.00",
                "employer_social_security_rate": "23.75",
                "withholding_rate": "10.00",
                "due_date": "2026-07-31",
                "bank_account": str(bank_account.pk),
                "create_scheduled_records": True,
                "notes": "July salary",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        payload = response.json()
        self.assertEqual(payload["result"]["netPaymentAmount"], "919.00")
        self.assertEqual(payload["result"]["socialSecurityTotal"], "382.25")
        calculation = CompanyPayrollCalculation.objects.get(profile=profile)
        self.assertEqual(calculation.net_payment_amount, Decimal("919.00"))
        self.assertEqual(len(payload["calculation"]["scheduledRecordIds"]), 3)
        self.assertEqual(
            CompanyFinancialRecord.objects.filter(
                profile=profile,
                calculation_source__in=["payroll_net", "payroll_social_security", "payroll_withholding"],
            ).count(),
            3,
        )
        self.assertFalse(profile.tax_obligations.exists())

    def test_paying_payroll_calculation_creates_paid_net_movement_once(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        employee = CompanyEmployee.objects.create(profile=profile, name="Worker", is_active=True)
        bank_account = CompanyBankAccount.objects.create(
            profile=profile,
            label="Main",
            current_balance=Decimal("1000.00"),
        )
        self.client.force_login(self.user)

        create_response = self.client.post(
            reverse("api:company_payroll_calculator"),
            data=json.dumps({
                "employee": str(employee.pk),
                "payment_kind": "salary",
                "period_month": "2026-07-01",
                "gross_amount": "1000.00",
                "taxable_allowances": "100.00",
                "non_taxable_allowances": "50.00",
                "subject_to_social_security": True,
                "employee_social_security_rate": "11.00",
                "employer_social_security_rate": "23.75",
                "withholding_rate": "10.00",
                "due_date": "2026-07-31",
                "bank_account": str(bank_account.pk),
                "create_scheduled_records": True,
                "notes": "July salary",
            }),
            content_type="application/json",
        )

        self.assertEqual(create_response.status_code, 201, create_response.content)
        calculation = CompanyPayrollCalculation.objects.get(profile=profile)
        self.assertIsNotNone(calculation.net_payment_record_id)

        payment_response = self.client.post(
            reverse("api:company_payroll_payment", args=[calculation.pk]),
            data=json.dumps({"bank_account": str(bank_account.pk)}),
            content_type="application/json",
        )

        self.assertEqual(payment_response.status_code, 201, payment_response.content)
        payment_record = CompanyFinancialRecord.objects.get(
            profile=profile,
            calculation_source="payroll_net",
            calculation_source_id=calculation.pk,
        )
        self.assertEqual(payment_record.record_type, "payroll")
        self.assertEqual(payment_record.payment_status, "paid")
        self.assertFalse(payment_record.is_scheduled)
        self.assertEqual(payment_record.total_amount, calculation.net_payment_amount)
        bank_account.refresh_from_db()
        self.assertEqual(bank_account.current_balance, Decimal("81.00"))

        repeat_response = self.client.post(
            reverse("api:company_payroll_payment", args=[calculation.pk]),
            data=json.dumps({"bank_account": str(bank_account.pk)}),
            content_type="application/json",
        )

        self.assertEqual(repeat_response.status_code, 200, repeat_response.content)
        self.assertEqual(
            CompanyFinancialRecord.objects.filter(
                profile=profile,
                calculation_source="payroll_net",
                calculation_source_id=calculation.pk,
            ).count(),
            1,
        )
        bank_account.refresh_from_db()
        self.assertEqual(bank_account.current_balance, Decimal("81.00"))

    def test_monthly_salary_payment_uses_employee_and_company_defaults(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        employee = CompanyEmployee.objects.create(
            profile=profile,
            name="Monthly worker",
            default_gross_salary=Decimal("1000.00"),
            is_active=True,
        )
        CompanyFiscalSettings.objects.create(
            profile=profile,
            default_irs_withholding_rate=Decimal("10.00"),
        )
        bank_account = CompanyBankAccount.objects.create(
            profile=profile,
            label="Main",
            current_balance=Decimal("1000.00"),
            is_default=True,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_salary_payment"),
            data=json.dumps({"employee": str(employee.pk)}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        calculation = CompanyPayrollCalculation.objects.get(profile=profile, employee=employee, payment_kind="salary")
        record = CompanyFinancialRecord.objects.get(
            profile=profile,
            calculation_source="payroll_net",
            calculation_source_id=calculation.pk,
        )
        self.assertEqual(record.payment_status, "paid")
        self.assertEqual(record.record_type, "payroll")
        self.assertEqual(record.total_amount, calculation.net_payment_amount)
        self.assertIsNone(record.bank_reconciled_at)
        self.assertTrue(profile.financial_records.filter(calculation_source="payroll_social_security").exists())
        self.assertTrue(profile.financial_records.filter(calculation_source="payroll_withholding").exists())
        pending = self.client.get(reverse("api:company_bank_reconciliation")).json()["pendingRecords"]
        self.assertIn(record.pk, {item["id"] for item in pending})

        bank_account.refresh_from_db()
        balance_after_payment = bank_account.current_balance
        repeat_response = self.client.post(
            reverse("api:company_salary_payment"),
            data=json.dumps({"employee": str(employee.pk)}),
            content_type="application/json",
        )

        self.assertEqual(repeat_response.status_code, 200, repeat_response.content)
        self.assertEqual(
            CompanyFinancialRecord.objects.filter(
                profile=profile,
                calculation_source="payroll_net",
                calculation_source_id=calculation.pk,
            ).count(),
            1,
        )
        bank_account.refresh_from_db()
        self.assertEqual(bank_account.current_balance, balance_after_payment)

    def test_hourly_salary_payment_uses_worked_days_and_employee_social_security(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Hourly Co", nipc="123456789")
        employee = CompanyEmployee.objects.create(
            profile=profile,
            name="Hourly worker",
            pay_basis="hourly",
            hourly_rate_override=Decimal("20.0000"),
            contractual_daily_hours=Decimal("8.00"),
            contractual_weekly_hours=Decimal("40.00"),
            employee_social_security_rate=Decimal("5.00"),
            employer_social_security_rate=Decimal("10.00"),
            is_active=True,
        )
        CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("10000.00"), is_default=True)
        self.client.force_login(self.user)

        status_payload = self.client.get(reverse("api:company_salary_payment")).json()
        worker = next(item for item in status_payload["employees"] if item["id"] == employee.pk)
        self.assertEqual((worker["hourlyRate"], worker["dailyHours"], worker["weeklyHours"]), ("20.0000", "8.00", "40.00"))
        self.assertEqual(worker["employeeSocialSecurityRate"], "5.00")

        response = self.client.post(
            reverse("api:company_salary_payment"),
            data=json.dumps({"employee": str(employee.pk), "worked_days": "5.5"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        calculation = CompanyPayrollCalculation.objects.get(profile=profile, employee=employee)
        self.assertEqual(calculation.gross_amount, Decimal("635.56"))
        self.assertEqual(calculation.employee_social_security_amount, Decimal("31.78"))
        self.assertEqual(calculation.employer_social_security_amount, Decimal("63.56"))
        self.assertEqual(calculation.net_payment_amount, Decimal("603.78"))

    def test_salary_payment_supports_selected_month(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Monthly Co", nipc="123456789")
        employee = CompanyEmployee.objects.create(
            profile=profile,
            name="Monthly worker",
            default_gross_salary=Decimal("1000.00"),
        )
        CompanyBankAccount.objects.create(
            profile=profile,
            label="Main",
            current_balance=Decimal("2000.00"),
            is_default=True,
        )
        self.client.force_login(self.user)

        payload = self.client.get(reverse("api:company_salary_payment"), {"month": "2026-05"}).json()
        self.assertEqual(payload["period"], "2026-05-01")
        response = self.client.post(
            reverse("api:company_salary_payment"),
            data=json.dumps({"employee": str(employee.pk), "period_month": "2026-05"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(CompanyPayrollCalculation.objects.get().period_month, date(2026, 5, 1))

    def test_hourly_salary_uses_accountant_monthly_proration(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Payroll Co", nipc="123456789")
        employee = CompanyEmployee.objects.create(
            profile=profile,
            name="Worker",
            pay_basis="hourly",
            hourly_rate_override=Decimal("3.0988"),
            contractual_daily_hours=Decimal("8.00"),
            contractual_weekly_hours=Decimal("40.00"),
            employee_social_security_rate=Decimal("11.00"),
            employer_social_security_rate=Decimal("23.75"),
            subject_to_social_security=True,
        )
        CompanyBankAccount.objects.create(
            profile=profile,
            label="Main",
            current_balance=Decimal("1000.00"),
            is_default=True,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_salary_payment"),
            data=json.dumps({
                "employee": str(employee.pk),
                "period_month": "2026-11",
                "worked_days": "18",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        calculation = CompanyPayrollCalculation.objects.get()
        self.assertEqual(calculation.gross_amount, Decimal("322.28"))
        self.assertEqual(calculation.employee_social_security_amount, Decimal("35.45"))
        self.assertEqual(calculation.employer_social_security_amount, Decimal("76.54"))
        self.assertEqual(calculation.net_payment_amount, Decimal("286.83"))

    def test_salary_payment_lock_targets_only_payroll_row(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Payroll Co", nipc="123456789")
        employee = CompanyEmployee.objects.create(profile=profile, name="Worker", default_gross_salary=Decimal("1000.00"))
        account = CompanyBankAccount.objects.create(profile=profile, label="Main", current_balance=Decimal("2000.00"), is_default=True)
        calculation = CompanyPayrollCalculation.objects.create(
            profile=profile,
            employee=employee,
            payment_kind="salary",
            period_month=date(2026, 5, 1),
            gross_amount=Decimal("1000.00"),
            net_payment_amount=Decimal("1000.00"),
            total_company_cost=Decimal("1000.00"),
            due_date=date(2026, 5, 31),
            bank_account=account,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_payroll_payment", args=[calculation.pk]),
            data=json.dumps({"bank_account": str(account.pk)}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201, response.content)

    def test_employee_hourly_form_update_preserves_hidden_monthly_salary(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Hourly Co", nipc="123456789")
        employee = CompanyEmployee.objects.create(
            profile=profile,
            name="Hourly worker",
            pay_basis="monthly",
            default_gross_salary=Decimal("1000.00"),
        )
        self.client.force_login(self.user)

        response = self.client.patch(
            reverse("api:company_resource_detail", args=["employees", employee.pk]),
            data=json.dumps({
                "name": "Hourly worker updated",
                "nif": "",
                "niss": "",
                "role": "employee",
                "contract_type": "",
                "pay_basis": "hourly",
                "contractual_daily_hours": "7.50",
                "contractual_weekly_hours": "37.50",
                "hourly_rate_override": "15.0000",
                "subject_to_social_security": True,
                "employee_social_security_rate": "11.00",
                "employer_social_security_rate": "23.75",
                "is_active": True,
                "notes": "",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200, response.content)
        employee.refresh_from_db()
        self.assertEqual(employee.default_gross_salary, Decimal("1000.00"))
        self.assertEqual(employee.contractual_monthly_hours, Decimal("162.50"))
        self.assertEqual(employee.hourly_rate_override, Decimal("15.0000"))

    def test_employee_hourly_rate_accepts_four_decimal_places(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="Hourly Co", nipc="123456789")
        employee = CompanyEmployee.objects.create(
            profile=profile,
            name="Hourly worker",
            pay_basis="hourly",
            hourly_rate_override=Decimal("3.0000"),
            contractual_weekly_hours=Decimal("40.00"),
        )
        self.client.force_login(self.user)

        response = self.client.patch(
            reverse("api:company_resource_detail", args=["employees", employee.pk]),
            data=json.dumps({
                "name": employee.name,
                "role": "employee",
                "pay_basis": "hourly",
                "contractual_daily_hours": "8.00",
                "contractual_weekly_hours": "40.00",
                "hourly_rate_override": "3.0988",
                "subject_to_social_security": True,
                "employee_social_security_rate": "11.00",
                "employer_social_security_rate": "23.75",
                "is_active": True,
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200, response.content)
        employee.refresh_from_db()
        self.assertEqual(employee.hourly_rate_override, Decimal("3.0988"))

    def test_repeating_company_record_prefills_editable_form_and_resets_payment_state(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Monthly office rent",
            issue_date=date(2026, 7, 1),
            due_date=date(2026, 7, 8),
            payment_date=date(2026, 7, 8),
            amount_without_vat=Decimal("500.00"),
            vat_amount=Decimal("115.00"),
            total_amount=Decimal("615.00"),
            category="Rent",
            payment_status="paid",
            is_scheduled=False,
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("api:company_resource_form", args=["records"]),
            {"repeat": str(record.pk)},
        )

        self.assertEqual(response.status_code, 200, response.content)
        fields = {field["name"]: field for field in response.json()["fields"]}
        self.assertEqual(response.json()["repeatedFrom"]["id"], record.pk)
        self.assertEqual(fields["description"]["value"], "Monthly office rent")
        self.assertEqual(fields["amount_without_vat"]["value"], "500.00")
        self.assertEqual(fields["payment_status"]["value"], "unpaid")
        self.assertEqual(fields["payment_date"]["value"], "")
        self.assertEqual(fields["document"]["value"], "")

    def test_company_fiscal_calculator_applies_transaction_defaults(self):
        CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_fiscal_calculator"),
            data=json.dumps({
                "action": "transaction",
                "record_type": "expense",
                "amount_without_vat": "100.00",
                "vat_rate": "0.00",
                "withholding_rate": "0.00",
                "vat_treatment": "not_subject",
                "service_kind": "rent",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        result = response.json()["result"]
        self.assertEqual(result["withholdingRate"], "25.00")
        self.assertEqual(result["withholdingAmount"], "25.00")
        withholding = next(component for component in result["components"] if component["key"] == "withholding")
        self.assertEqual(withholding["entity"], "Autoridade Tributaria e Aduaneira")
        self.assertEqual(withholding["responsibleParty"], "Empresa pagadora")

    def test_company_fiscal_calculator_creates_stamp_duty_obligation_once(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        fiscal_settings = CompanyFiscalSettings.objects.create(profile=profile)
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Lease start",
            issue_date=date(2026, 7, 14),
            amount_without_vat=Decimal("1000.00"),
            vat_amount=Decimal("0.00"),
            withholding_amount=Decimal("0.00"),
            total_amount=Decimal("1000.00"),
            category="rent",
            service_kind="lease_start",
            vat_treatment="not_subject",
            fiscal_breakdown={
                "components": [
                    {
                        "key": "stamp_duty_commercial_lease_start_monthly_rent",
                        "label": "Imposto do Selo",
                        "baseAmount": "1000.00",
                        "rate": "10.00",
                        "amount": "100.00",
                        "entity": fiscal_settings.tax_payment_entities["stamp_duty"],
                        "responsibleParty": "Entidade obrigada pela comunicacao/pagamento do contrato",
                        "notes": "Contrato de arrendamento.",
                        "direction": "payable",
                    }
                ]
            },
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_fiscal_calculator"),
            data=json.dumps({
                "action": "seed_period_obligations",
                "year": "2026",
                "month": "7",
            }),
            content_type="application/json",
        )
        second_response = self.client.post(
            reverse("api:company_fiscal_calculator"),
            data=json.dumps({
                "action": "seed_period_obligations",
                "year": "2026",
                "month": "7",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(second_response.status_code, 201)
        self.assertEqual(response.json()["createdCount"], 1)
        self.assertEqual(second_response.json()["createdCount"], 0)
        obligation = CompanyTaxObligation.objects.get(profile=profile, obligation_type="stamp_duty")
        self.assertEqual(obligation.estimated_amount, Decimal("100.00"))
        self.assertEqual(obligation.payment_entity, "Autoridade Tributaria e Aduaneira")
        self.assertEqual(obligation.responsible_party, "Entidade obrigada pela comunicacao/pagamento do contrato")

    def test_company_fiscal_obligations_are_aggregated_by_payment_entity(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        fiscal_settings = CompanyFiscalSettings.objects.create(profile=profile)
        CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Independent service",
            issue_date=date(2026, 7, 14),
            amount_without_vat=Decimal("200.00"),
            withholding_amount=Decimal("46.00"),
            total_amount=Decimal("154.00"),
            category="Services",
            service_kind="independent_service",
            payment_status="paid",
        )
        CompanyPayrollCalculation.objects.create(
            profile=profile,
            period_month=date(2026, 7, 1),
            gross_amount=Decimal("1000.00"),
            employee_social_security_amount=Decimal("110.00"),
            employer_social_security_amount=Decimal("237.50"),
            total_company_cost=Decimal("1237.50"),
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_fiscal_calculator"),
            data=json.dumps({"action": "seed_period_obligations", "year": "2026", "month": "7"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        obligations = list(profile.tax_obligations.order_by("payment_entity"))
        self.assertEqual(len(obligations), 2)
        self.assertEqual(
            {obligation.payment_entity for obligation in obligations},
            {
                fiscal_settings.tax_payment_entities["withholding"],
                fiscal_settings.tax_payment_entities["social_security"],
            },
        )
        self.assertEqual(
            profile.tax_obligations.get(payment_entity=fiscal_settings.tax_payment_entities["withholding"]).estimated_amount,
            Decimal("46.00"),
        )
        self.assertEqual(
            profile.tax_obligations.get(payment_entity=fiscal_settings.tax_payment_entities["social_security"]).estimated_amount,
            Decimal("347.50"),
        )

    def test_paying_tax_obligation_creates_outgoing_record_and_is_idempotent(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        bank_account = CompanyBankAccount.objects.create(
            profile=profile,
            label="Main",
            current_balance=Decimal("1000.00"),
        )
        record = CompanyFinancialRecord.objects.create(
            profile=profile,
            created_by=self.user,
            record_type="expense",
            description="Consulting",
            issue_date=date(2026, 7, 14),
            amount_without_vat=Decimal("100.00"),
            withholding_amount=Decimal("23.00"),
            total_amount=Decimal("77.00"),
            category="Services",
            service_kind="independent_service",
            payment_status="paid",
        )
        self.client.force_login(self.user)
        seed_response = self.client.post(
            reverse("api:company_fiscal_calculator"),
            data=json.dumps({"action": "seed_period_obligations", "year": "2026", "month": "7"}),
            content_type="application/json",
        )
        self.assertEqual(seed_response.status_code, 201, seed_response.content)
        obligation = profile.tax_obligations.get()

        payment_response = self.client.post(
            reverse("api:company_tax_obligation_pay", args=[obligation.pk]),
            data=json.dumps({"bank_account": str(bank_account.pk)}),
            content_type="application/json",
        )

        self.assertEqual(payment_response.status_code, 201, payment_response.content)
        obligation.refresh_from_db()
        bank_account.refresh_from_db()
        payment_record = CompanyFinancialRecord.objects.get(
            profile=profile,
            calculation_source="tax_obligation",
            calculation_source_id=obligation.pk,
        )
        self.assertEqual(obligation.status, "paid")
        self.assertEqual(payment_record.record_type, "tax")
        self.assertEqual(payment_record.payment_status, "paid")
        self.assertEqual(payment_record.total_amount, Decimal("23.00"))
        self.assertEqual(bank_account.current_balance, Decimal("977.00"))

        repeat_response = self.client.post(
            reverse("api:company_tax_obligation_pay", args=[obligation.pk]),
            data=json.dumps({"bank_account": str(bank_account.pk)}),
            content_type="application/json",
        )
        self.assertEqual(repeat_response.status_code, 200, repeat_response.content)
        self.assertEqual(
            CompanyFinancialRecord.objects.filter(
                profile=profile,
                calculation_source="tax_obligation",
                calculation_source_id=obligation.pk,
            ).count(),
            1,
        )
        bank_account.refresh_from_db()
        self.assertEqual(bank_account.current_balance, Decimal("977.00"))

        next_seed_response = self.client.post(
            reverse("api:company_fiscal_calculator"),
            data=json.dumps({"action": "seed_period_obligations", "year": "2026", "month": "7"}),
            content_type="application/json",
        )
        self.assertEqual(next_seed_response.status_code, 201)
        self.assertEqual(next_seed_response.json()["createdCount"], 0)
        self.assertFalse(profile.tax_obligations.exclude(status="paid").exists())

    def test_bulk_paying_tax_obligations_creates_one_outgoing_record_per_selection(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        bank_account = CompanyBankAccount.objects.create(
            profile=profile,
            label="Main",
            current_balance=Decimal("1000.00"),
        )
        obligations = [
            CompanyTaxObligation.objects.create(
                profile=profile,
                obligation_type="other",
                title="Finanças julho",
                calculation_key="fiscal:entity:financas",
                period_start=date(2026, 7, 1),
                period_end=date(2026, 7, 31),
                due_date=date(2026, 8, 20),
                estimated_amount=Decimal("10.00"),
                payment_entity="Finanças",
            ),
            CompanyTaxObligation.objects.create(
                profile=profile,
                obligation_type="social_security",
                title="Segurança Social julho",
                calculation_key="fiscal:entity:seguranca-social",
                period_start=date(2026, 7, 1),
                period_end=date(2026, 7, 31),
                due_date=date(2026, 8, 20),
                estimated_amount=Decimal("20.00"),
                payment_entity="Segurança Social",
            ),
        ]
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("api:company_resource_bulk", args=["obligations"]),
            data=json.dumps({
                "item_ids": [str(obligation.pk) for obligation in obligations],
                "bulk_pay": "1",
                "bulk_bank_account": str(bank_account.pk),
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["paidCount"], 2)
        self.assertEqual(
            CompanyFinancialRecord.objects.filter(
                profile=profile,
                calculation_source="tax_obligation",
            ).count(),
            2,
        )
        self.assertEqual(
            sum(
                record.total_amount
                for record in CompanyFinancialRecord.objects.filter(profile=profile, record_type="tax")
            ),
            Decimal("30.00"),
        )
        bank_account.refresh_from_db()
        self.assertEqual(bank_account.current_balance, Decimal("970.00"))

    def test_financial_record_form_uses_type_specific_tax_rules(self):
        profile = CompanyProfile.objects.create(owner=self.user, display_name="API Company", nipc="123456789")
        CompanyFiscalSettings.objects.create(profile=profile)

        draft_form = CompanyFinancialRecordForm(profile=profile)
        self.assertEqual(draft_form.initial["payment_status"], "paid")

        income_form = CompanyFinancialRecordForm(
            data={
                "record_type": "income",
                "description": "Consulting service",
                "issue_date": "2026-07-15",
                "category": "Prestação de serviços",
                "amount_without_vat": "100.00",
                "vat_rate": "23.00",
                "withholding_rate": "0.00",
                "service_kind": "independent_service",
                "payment_status": "issued",
                "accounting_status": "to_review",
                "is_scheduled": "false",
            },
            profile=profile,
        )
        self.assertTrue(income_form.is_valid(), income_form.errors)
        self.assertEqual(income_form.cleaned_data["total_amount"], Decimal("123.00"))

        payroll_form = CompanyFinancialRecordForm(
            data={
                "record_type": "payroll",
                "description": "July salary",
                "issue_date": "2026-07-31",
                "category": "",
                "amount_without_vat": "1000.00",
                "vat_rate": "23.00",
                "withholding_rate": "11.50",
                "service_kind": "other",
                "payment_status": "unpaid",
                "accounting_status": "to_review",
                "is_scheduled": "false",
            },
            profile=profile,
        )
        self.assertTrue(payroll_form.is_valid(), payroll_form.errors)
        self.assertEqual(payroll_form.cleaned_data["category"], "Remunerações")
        self.assertEqual(payroll_form.cleaned_data["vat_amount"], Decimal("0.00"))
        self.assertEqual(payroll_form.cleaned_data["withholding_amount"], Decimal("115.00"))
        self.assertEqual(payroll_form.cleaned_data["total_amount"], Decimal("885.00"))
        payroll = payroll_form.save(commit=False)
        self.assertEqual(payroll.vat_treatment, "not_subject")


class ProjectApiTests(TestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(
            username="project-owner",
            email="project-owner@example.com",
            password="StrongPass123!",
            language="pt",
        )
        self.member = CustomUser.objects.create_user(
            username="project-member",
            email="project-member@example.com",
            password="StrongPass123!",
            language="pt",
        )
        self.other = CustomUser.objects.create_user(
            username="project-other",
            email="project-other@example.com",
            password="StrongPass123!",
        )

    def test_personal_project_isolated_and_hidden_from_main_movements(self):
        self.client.force_login(self.owner)
        created = self.client.post(
            reverse("api:personal_projects"),
            data=json.dumps({
                "name": "Casa",
                "budget": "1000.00",
                "source_account": "Poupança",
            }),
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        project_id = created.json()["project"]["id"]

        movement = self.client.post(
            reverse("api:personal_project_transactions", args=[project_id]),
            data=json.dumps({
                "description": "Tinta",
                "amount": "100.00",
                "category": "materials",
                "transaction_type": "expense",
            }),
            content_type="application/json",
        )
        self.assertEqual(movement.status_code, 201, movement.content)
        self.client.patch(
            reverse("api:personal_project_detail", args=[project_id]),
            data=json.dumps({"show_in_main_movements": False}),
            content_type="application/json",
        )

        dashboard = self.client.get(reverse("api:personal_dashboard"))
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.json()["transactions"], [])
        detail = self.client.get(reverse("api:personal_project_detail", args=[project_id]))
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.json()["project"]["transactions"]), 1)

        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("api:personal_project_detail", args=[project_id])).status_code, 400)

    def test_project_movement_calculates_selected_tax_and_supports_no_tax(self):
        self.client.force_login(self.owner)
        project = Project.objects.create(user=self.owner, name="Jardim", budget=Decimal("1000.00"))

        with_tax = self.client.post(
            reverse("api:personal_project_transactions", args=[project.pk]),
            data=json.dumps({
                "description": "Materiais",
                "amount": "100.00",
                "category": "materials",
                "transaction_type": "expense",
                "tax_type": "vat",
                "tax_rate": "23.00",
                "tax_entity": "Finanças",
            }),
            content_type="application/json",
        )
        self.assertEqual(with_tax.status_code, 201, with_tax.content)
        self.assertEqual(with_tax.json()["transaction"]["baseAmount"], "100.00")
        self.assertEqual(with_tax.json()["transaction"]["taxAmount"], "23.00")
        self.assertEqual(with_tax.json()["transaction"]["totalAmount"], "123.00")
        tax = ProjectTax.objects.get(project=project, source_transaction__isnull=False)
        self.assertEqual(tax.base_amount, Decimal("100.00"))
        self.assertEqual(tax.rate, Decimal("23.0000"))
        self.assertEqual(tax.amount, Decimal("23.00"))

        without_tax = self.client.post(
            reverse("api:personal_project_transactions", args=[project.pk]),
            data=json.dumps({
                "description": "Ferramentas",
                "amount": "50.00",
                "category": "tools",
                "transaction_type": "expense",
                "tax_type": "none",
            }),
            content_type="application/json",
        )
        self.assertEqual(without_tax.status_code, 201, without_tax.content)
        self.assertEqual(without_tax.json()["transaction"]["totalAmount"], "50.00")
        self.assertEqual(ProjectTax.objects.filter(project=project).count(), 1)
        self.assertEqual(Transaction.objects.filter(project=project).aggregate(total=Sum("amount"))["total"], Decimal("173.00"))

        paid = self.client.post(
            reverse("api:personal_project_tax_pay", args=[project.pk, tax.pk]),
            content_type="application/json",
        )
        self.assertEqual(paid.status_code, 200, paid.content)
        tax.refresh_from_db()
        self.assertIsNotNone(tax.source_transaction_id)
        self.assertIsNotNone(tax.transaction_id)
        self.assertNotEqual(tax.source_transaction_id, tax.transaction_id)

    def test_personal_project_invitation_requires_acceptance_and_grants_scoped_access(self):
        project = Project.objects.create(user=self.owner, name="Casa partilhada", budget=Decimal("1500.00"))
        self.client.force_login(self.owner)
        invite_response = self.client.post(
            reverse("api:personal_project_invitation", args=[project.pk]),
            data=json.dumps({"user_identifier": self.member.email, "role": "viewer"}),
            content_type="application/json",
        )
        self.assertEqual(invite_response.status_code, 201, invite_response.content)
        invitation = ProjectMembershipInvitation.objects.get(project=project, invited_user=self.member)
        self.assertFalse(ProjectMember.objects.filter(project=project, user=self.member).exists())

        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("api:personal_project_detail", args=[project.pk])).status_code, 400)
        notifications = self.client.get(reverse("api:notifications"))
        self.assertEqual(notifications.status_code, 200)
        self.assertEqual(notifications.json()["pendingProjectInvitationsCount"], 1)
        self.assertEqual(notifications.json()["items"][0]["kind"], "project-invitation")

        accept_response = self.client.post(
            reverse("api:project_invitation_respond", args=[invitation.pk]),
            data=json.dumps({"action": "accept"}),
            content_type="application/json",
        )
        self.assertEqual(accept_response.status_code, 200, accept_response.content)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, ProjectMembershipInvitation.STATUS_ACCEPTED)
        self.assertTrue(ProjectMember.objects.filter(project=project, user=self.member, role="viewer").exists())
        detail = self.client.get(reverse("api:personal_project_detail", args=[project.pk]))
        self.assertEqual(detail.status_code, 200, detail.content)
        self.assertFalse(detail.json()["project"]["canEdit"])
        self.assertEqual(detail.json()["project"]["members"][0]["username"], self.member.username)
        denied_movement = self.client.post(
            reverse("api:personal_project_transactions", args=[project.pk]),
            data=json.dumps({"description": "Não autorizado", "amount": "10.00"}),
            content_type="application/json",
        )
        self.assertEqual(denied_movement.status_code, 400)

        self.client.force_login(self.owner)
        duplicate = self.client.post(
            reverse("api:personal_project_invitation", args=[project.pk]),
            data=json.dumps({"user_identifier": self.member.username}),
            content_type="application/json",
        )
        self.assertEqual(duplicate.status_code, 400)

    def test_paid_project_tax_creates_a_personal_outgoing_movement(self):
        self.client.force_login(self.owner)
        project = Project.objects.create(user=self.owner, name="Carro", budget=Decimal("2000.00"))
        response = self.client.post(
            reverse("api:personal_project_taxes", args=[project.pk]),
            data=json.dumps({
                "tax_type": "other",
                "description": "Taxa municipal",
                "entity": "Câmara",
                "amount": "25.00",
                "status": "paid",
            }),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        tax = ProjectTax.objects.get(project=project)
        self.assertEqual(tax.status, "paid")
        self.assertIsNotNone(tax.transaction_id)
        self.assertEqual(Transaction.objects.filter(project=project).count(), 1)

    def test_company_project_members_records_documents_and_taxes_are_scoped(self):
        profile = CompanyProfile.objects.create(owner=self.owner, display_name="Obras XP", nipc="123456789")
        account = CompanyBankAccount.objects.create(profile=profile, label="Conta obras", current_balance=Decimal("5000.00"))
        CompanyMembership.objects.create(
            profile=profile,
            user=self.member,
            access_role=CompanyMembership.ROLE_EMPLOYEE,
            can_manage_records=True,
            can_manage_documents=True,
        )
        self.client.force_login(self.owner)
        created = self.client.post(
            reverse("api:company_projects"),
            data=json.dumps({
                "name": "Remodelação",
                "budget": "3000.00",
                "company_bank_account": str(account.pk),
                "members": [str(self.member.pk)],
                "member_role": "editor",
            }),
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        project_id = created.json()["project"]["id"]
        self.assertTrue(ProjectMember.objects.filter(project_id=project_id, user=self.member).exists())

        self.client.force_login(self.member)
        detail = self.client.get(reverse("api:company_project_detail", args=[project_id]))
        self.assertEqual(detail.status_code, 200, detail.content)
        record = self.client.post(
            reverse("api:company_project_records", args=[project_id]),
            data=json.dumps({
                "record_type": "expense",
                "description": "Materiais",
                "issue_date": "2026-07-16",
                "amount_without_vat": "100.00",
                "vat_rate": "23.00",
                "withholding_rate": "0.00",
                "category": "Materiais",
                "service_kind": "operational",
                "payment_status": "unpaid",
                "accounting_status": "to_review",
            }),
            content_type="application/json",
        )
        self.assertEqual(record.status_code, 201, record.content)
        self.assertTrue(CompanyFinancialRecord.objects.filter(project_id=project_id).exists())
        self.assertTrue(ProjectTax.objects.filter(project_id=project_id, source_company_record__isnull=False, tax_type="vat", amount=Decimal("23.00")).exists())
        auto_tax = ProjectTax.objects.get(project_id=project_id, source_company_record__isnull=False, tax_type="vat")
        self.client.force_login(self.owner)
        paid_auto_tax = self.client.post(
            reverse("api:company_project_tax_pay", args=[project_id, auto_tax.pk]),
            content_type="application/json",
        )
        self.assertEqual(paid_auto_tax.status_code, 200, paid_auto_tax.content)
        self.assertEqual(paid_auto_tax.json()["project"]["summary"]["taxesPaid"], "23.00")
        generic_record = self.client.post(
            reverse("api:company_resource_list", args=["records"]),
            data=json.dumps({
                "record_type": "expense",
                "description": "Ferramentas",
                "project": str(project_id),
                "issue_date": "2026-07-16",
                "amount_without_vat": "50.00",
                "vat_rate": "6.00",
                "withholding_rate": "0.00",
                "category": "Ferramentas",
                "service_kind": "operational",
                "payment_status": "unpaid",
                "accounting_status": "to_review",
            }),
            content_type="application/json",
        )
        self.assertEqual(generic_record.status_code, 201, generic_record.content)
        self.assertTrue(ProjectTax.objects.filter(source_company_record_id=generic_record.json()["id"], rate=Decimal("6.0000")).exists())
        document = self.client.post(
            reverse("api:company_project_documents", args=[project_id]),
            data=json.dumps({
                "title": "Fatura materiais",
                "document_type": "received_invoice",
                "issue_date": "2026-07-16",
                "extracted_total": "123.00",
                "status": "to_review",
                "accounting_status": "to_review",
            }),
            content_type="application/json",
        )
        self.assertEqual(document.status_code, 201, document.content)
        self.assertTrue(CompanyDocument.objects.filter(project_id=project_id).exists())
        tax = self.client.post(
            reverse("api:company_project_taxes", args=[project_id]),
            data=json.dumps({"description": "IVA projeto", "amount": "23.00", "status": "paid"}),
            content_type="application/json",
        )
        self.assertEqual(tax.status_code, 201, tax.content)
        self.assertTrue(CompanyFinancialRecord.objects.filter(project_id=project_id, record_type="tax").exists())

        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("api:company_project_detail", args=[project_id])).status_code, 400)


class CompanyTimesheetPayrollTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="timesheet-admin",
            email="timesheet@example.com",
            password="StrongPass123!",
            language="en",
        )
        self.profile = CompanyProfile.objects.create(owner=self.user, display_name="Timesheet Company", nipc="213345567")
        CompanyFiscalSettings.objects.create(profile=self.profile)
        self.bank = CompanyBankAccount.objects.create(
            profile=self.profile,
            label="Payroll account",
            is_default=True,
            current_balance=Decimal("10000.00"),
        )
        self.employee = CompanyEmployee.objects.create(
            profile=self.profile,
            name="Hourly Worker",
            default_gross_salary=Decimal("100.00"),
            contractual_monthly_hours=Decimal("1.00"),
            pay_basis="monthly",
            is_active=True,
        )
        self.client.force_login(self.user)

    def test_timesheet_keeps_multiple_entities_and_rejects_overlaps(self):
        first = self.client.post(
            reverse("api:company_timesheets"),
            data=json.dumps({
                "employee": str(self.employee.pk),
                "started_at": "2026-07-01T08:00:00+01:00",
                "ended_at": "2026-07-01T09:00:00+01:00",
                "work_entity": "Client A",
                "status": "approved",
            }),
            content_type="application/json",
        )
        self.assertEqual(first.status_code, 201, first.content)
        second = self.client.post(
            reverse("api:company_timesheets"),
            data=json.dumps({
                "employee": str(self.employee.pk),
                "started_at": "2026-07-01T09:00:00+01:00",
                "ended_at": "2026-07-01T10:00:00+01:00",
                "work_entity": "Client B",
                "status": "approved",
            }),
            content_type="application/json",
        )
        self.assertEqual(second.status_code, 201, second.content)
        overlap = self.client.post(
            reverse("api:company_timesheets"),
            data=json.dumps({
                "employee": str(self.employee.pk),
                "started_at": "2026-07-01T09:30:00+01:00",
                "ended_at": "2026-07-01T10:30:00+01:00",
                "work_entity": "Client C",
            }),
            content_type="application/json",
        )
        self.assertEqual(overlap.status_code, 400)

        listing = self.client.get(reverse("api:company_timesheets"), {"month": "2026-07"})
        self.assertEqual(listing.status_code, 200, listing.content)
        self.assertEqual(len(listing.json()["entries"]), 2)
        self.assertEqual({entry["workEntity"] for entry in listing.json()["entries"]}, {"Client A", "Client B"})
        self.assertEqual(sum(entry["unpaidMinutes"] for entry in listing.json()["entries"]), 60)

    def test_salary_payment_can_settle_overtime_in_half_hour_batches(self):
        entry = self.client.post(
            reverse("api:company_timesheets"),
            data=json.dumps({
                "employee": str(self.employee.pk),
                "started_at": "2026-07-02T08:00:00+01:00",
                "ended_at": "2026-07-02T10:00:00+01:00",
                "work_entity": "Client A",
                "status": "approved",
            }),
            content_type="application/json",
        )
        self.assertEqual(entry.status_code, 201, entry.content)

        first_payment = self.client.post(
            reverse("api:company_salary_payment"),
            data=json.dumps({
                "employee": str(self.employee.pk),
                "overtime_policy": "capped",
                "overtime_cap_minutes": "30",
            }),
            content_type="application/json",
        )
        self.assertEqual(first_payment.status_code, 201, first_payment.content)
        self.assertEqual(CompanyTimeEntrySettlement.objects.count(), 1)
        self.assertEqual(CompanyTimeEntrySettlement.objects.first().minutes, 30)

        status_payload = self.client.get(reverse("api:company_salary_payment")).json()
        worker_payload = next(item for item in status_payload["employees"] if item["id"] == self.employee.pk)
        self.assertEqual(worker_payload["status"], "overtime_pending")
        self.assertEqual(worker_payload["unpaidOvertimeMinutes"], 30)

        second_payment = self.client.post(
            reverse("api:company_salary_payment"),
            data=json.dumps({
                "employee": str(self.employee.pk),
                "overtime_policy": "capped",
                "overtime_cap_minutes": "30",
            }),
            content_type="application/json",
        )
        self.assertEqual(second_payment.status_code, 201, second_payment.content)
        self.assertEqual(CompanyTimeEntrySettlement.objects.count(), 2)
        self.assertEqual(CompanyTimeEntrySettlement.objects.aggregate(total=Sum("minutes"))["total"], 60)

        repeat = self.client.post(
            reverse("api:company_salary_payment"),
            data=json.dumps({"employee": str(self.employee.pk), "overtime_policy": "all_hours"}),
            content_type="application/json",
        )
        self.assertEqual(repeat.status_code, 200, repeat.content)
        self.assertEqual(CompanyTimeEntrySettlement.objects.count(), 2)

    def test_previous_month_overtime_is_available_for_current_payment(self):
        previous = self.client.post(
            reverse("api:company_timesheets"),
            data=json.dumps({
                "employee": str(self.employee.pk),
                "started_at": "2026-06-02T08:00:00+01:00",
                "ended_at": "2026-06-02T10:00:00+01:00",
                "work_entity": "Previous month entity",
                "status": "approved",
            }),
            content_type="application/json",
        )
        self.assertEqual(previous.status_code, 201, previous.content)
        payment = self.client.post(
            reverse("api:company_salary_payment"),
            data=json.dumps({"employee": str(self.employee.pk), "overtime_policy": "all_hours"}),
            content_type="application/json",
        )
        self.assertEqual(payment.status_code, 201, payment.content)
        settlement = CompanyTimeEntrySettlement.objects.get()
        self.assertEqual(settlement.time_entry.started_at.date().month, 6)
        worker_payload = next(item for item in self.client.get(reverse("api:company_salary_payment")).json()["employees"] if item["id"] == self.employee.pk)
        self.assertEqual(worker_payload["unpaidOvertimeMinutes"], 0)
