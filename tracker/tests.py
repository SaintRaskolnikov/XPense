from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from tracker.models import Contribution, Goals, Subscription, Transaction
from user.models import CustomUser, Team


class TrackerAccessControlTests(TestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(
            username="owner",
            email="owner@example.com",
            password="StrongPass123!",
        )
        self.other = CustomUser.objects.create_user(
            username="other",
            email="other@example.com",
            password="StrongPass123!",
        )
        self.team = Team.objects.create(
            name="Owners",
            description="Owner team",
            creator=self.owner,
        )
        self.team.users.add(self.owner)

    def test_user_cannot_delete_another_users_transaction(self):
        transaction = Transaction.objects.create(
            user=self.owner,
            description="Private expense",
            amount=Decimal("12.50"),
            category="food",
        )

        self.client.force_login(self.other)
        response = self.client.post(
            reverse("tracker:delete_transaction", args=[transaction.transaction_hash])
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Transaction.objects.filter(pk=transaction.pk).exists())

    def test_user_cannot_delete_another_users_goal(self):
        goal = Goals.objects.create(
            user=self.owner,
            name="Private goal",
            category="food",
            target_amount=Decimal("100.00"),
            current_amount=Decimal("10.00"),
            target_date=date(2030, 1, 1),
        )

        self.client.force_login(self.other)
        response = self.client.post(reverse("tracker:delete_goal", args=[goal.pk]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Goals.objects.filter(pk=goal.pk).exists())

    def test_user_cannot_delete_another_users_subscription(self):
        subscription = Subscription.objects.create(
            user=self.owner,
            name="Private subscription",
            category="utilities",
            amount=Decimal("9.99"),
            periodicity="monthly",
        )

        self.client.force_login(self.other)
        response = self.client.post(
            reverse("tracker:delete_subscription", args=[subscription.pk])
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Subscription.objects.filter(pk=subscription.pk).exists())

    def test_user_cannot_exclude_another_users_contribution(self):
        transaction = Transaction.objects.create(
            user=self.owner,
            description="Team expense",
            amount=Decimal("40.00"),
            category="food",
            team=self.team,
        )
        contribution = Contribution.objects.create(
            transaction=transaction,
            user=self.owner,
            amount=Decimal("40.00"),
        )

        self.client.force_login(self.other)
        response = self.client.post(
            reverse("tracker:exclude_contribution", args=[contribution.pk])
        )

        self.assertEqual(response.status_code, 404)
        contribution.refresh_from_db()
        self.assertFalse(contribution.excluded)

    def test_user_cannot_list_members_for_team_they_do_not_belong_to(self):
        self.client.force_login(self.other)
        response = self.client.get(reverse("tracker:get_team_members", args=[self.team.pk]))

        self.assertEqual(response.status_code, 404)
