from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from tracker.models import Contribution, Subscription, TeamExpenseAlert, Transaction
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
