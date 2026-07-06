import json
from datetime import date
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from tracker.models import (
    CompanyBankAccount,
    CompanyDocument,
    CompanyFinancialRecord,
    CompanyProfile,
    Contribution,
    Goals,
    Subscription,
    TeamExpenseAlert,
    Transaction,
)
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
