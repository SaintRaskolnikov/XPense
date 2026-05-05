from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.db.utils import ProgrammingError
from django.urls import reverse

from tracker.models import Contribution, Goals, Subscription, TeamExpenseAlert, TeamSettlement, Transaction
from tracker.views import build_member_relations_for_user, build_team_debt_snapshot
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

    def test_delete_transaction_falls_back_when_alert_table_missing(self):
        transaction = Transaction.objects.create(
            user=self.owner,
            description="Shared expense",
            amount=Decimal("18.00"),
            category="food",
            team=self.team,
        )
        Contribution.objects.create(
            transaction=transaction,
            user=self.owner,
            amount=Decimal("18.00"),
            paid=True,
        )

        self.client.force_login(self.owner)
        with patch(
            "tracker.views.Transaction.delete",
            side_effect=ProgrammingError('relation "tracker_teamexpensealert" does not exist'),
        ), patch("tracker.views.model_table_exists", return_value=False):
            response = self.client.post(
                reverse("tracker:delete_transaction", args=[transaction.transaction_hash])
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Transaction.objects.filter(pk=transaction.pk).exists())
        self.assertEqual(Contribution.objects.filter(transaction_id=transaction.id).count(), 0)


class TrackerTemplateRenderTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="uiuser",
            email="uiuser@example.com",
            password="StrongPass123!",
            language="en",
        )
        self.team = Team.objects.create(
            name="UI Team",
            description="Render team",
            creator=self.user,
        )
        self.team.users.add(self.user)
        self.transaction = Transaction.objects.create(
            user=self.user,
            description="Coffee",
            amount=Decimal("3.50"),
            category="food",
        )
        self.team_transaction = Transaction.objects.create(
            user=self.user,
            description="Dinner",
            amount=Decimal("24.00"),
            category="food",
            team=self.team,
        )
        self.subscription = Subscription.objects.create(
            user=self.user,
            name="Music",
            category="entertainment",
            amount=Decimal("9.99"),
            periodicity="monthly",
        )
        self.goal = Goals.objects.create(
            user=self.user,
            name="Save",
            category="savings",
            target_amount=Decimal("100.00"),
            current_amount=Decimal("10.00"),
            target_date=date(2030, 1, 1),
        )
        Contribution.objects.create(
            transaction=self.team_transaction,
            user=self.user,
            amount=Decimal("24.00"),
        )
        self.client.force_login(self.user)

    def test_tracker_pages_render(self):
        urls = [
            reverse("tracker:dashboard"),
            reverse("tracker:add_transaction"),
            reverse("tracker:edit_transaction", args=[self.transaction.transaction_hash]),
            reverse("tracker:delete_transaction", args=[self.transaction.transaction_hash]),
            reverse("tracker:add_contribution", args=[self.team_transaction.transaction_hash]),
            reverse("tracker:goals_progress"),
            reverse("tracker:create_goal"),
            reverse("tracker:edit_goal", args=[self.goal.pk]),
            reverse("tracker:delete_goal", args=[self.goal.pk]),
            reverse("tracker:create_subscription"),
            reverse("tracker:edit_subscription", args=[self.subscription.pk]),
            reverse("tracker:delete_subscription", args=[self.subscription.pk]),
            reverse("tracker:user_subscriptions"),
            reverse("tracker:integrated_position"),
            reverse("tracker:team_details", args=[self.team.team_code]),
            reverse("tracker:notifications_center"),
        ]

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)


class TeamSplitFlowTests(TestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(
            username="payer",
            email="payer@example.com",
            password="StrongPass123!",
            language="en",
        )
        self.member = CustomUser.objects.create_user(
            username="member",
            email="member@example.com",
            password="StrongPass123!",
            language="en",
        )
        self.team = Team.objects.create(
            name="Family",
            description="Family split",
            creator=self.owner,
        )
        self.team.users.add(self.owner, self.member)
        self.transaction = Transaction.objects.create(
            user=self.owner,
            description="Dinner",
            amount=Decimal("100.00"),
            category="food",
            team=self.team,
            transaction_type="expense",
        )

    def test_invalid_split_total_is_rejected(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "exact",
                f"amount_{self.owner.id}": "40.00",
                f"amount_{self.member.id}": "40.00",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Contribution.objects.filter(transaction=self.transaction).count(), 0)

    def test_valid_split_creates_notifications_and_contributions(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                f"amount_{self.owner.id}": "50.00",
                f"amount_{self.member.id}": "50.00",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Contribution.objects.filter(transaction=self.transaction).count(), 2)
        self.assertEqual(
            self.member.team_expense_alerts.filter(transaction=self.transaction, is_read=False).count(),
            1,
        )

    def test_settlement_reduces_outstanding_balance(self):
        Contribution.objects.create(transaction=self.transaction, user=self.owner, amount=Decimal("50.00"))
        Contribution.objects.create(transaction=self.transaction, user=self.member, amount=Decimal("50.00"))

        self.client.force_login(self.member)
        response = self.client.post(
            reverse("tracker:record_team_settlement", args=[self.team.team_code]),
            data={
                "to_user": self.owner.id,
                "amount": "20.00",
                "note": "MB Way",
            },
        )
        self.assertEqual(response.status_code, 302)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.member, members, pair_debts)
        owner_relation = next(row for row in relations if row["member"].id == self.owner.id)
        self.assertEqual(owner_relation["you_owe"], Decimal("50.00"))

        settlement = TeamSettlement.objects.get(team=self.team, from_user=self.member, to_user=self.owner)
        self.assertEqual(settlement.status, TeamSettlement.STATUS_PENDING)

        self.client.force_login(self.owner)
        confirm_response = self.client.post(
            reverse(
                "tracker:confirm_team_settlement_receipt",
                args=[self.team.team_code, settlement.id],
            )
        )
        self.assertEqual(confirm_response.status_code, 302)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.member, members, pair_debts)
        owner_relation = next(row for row in relations if row["member"].id == self.owner.id)
        self.assertEqual(owner_relation["you_owe"], Decimal("30.00"))

    def test_notifications_center_lists_expense_and_pending_settlement(self):
        self.client.force_login(self.owner)
        self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "exact",
                "include_payer_in_split": "on",
                f"amount_{self.owner.id}": "50.00",
                f"amount_{self.member.id}": "50.00",
            },
        )
        self.client.force_login(self.member)
        self.client.post(
            reverse("tracker:record_team_settlement", args=[self.team.team_code]),
            data={
                "to_user": self.owner.id,
                "amount": "20.00",
                "note": "MB Way",
            },
        )

        self.client.force_login(self.owner)
        response = self.client.get(reverse("tracker:notifications_center"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Notifications")
        self.assertContains(response, self.team.name)
        self.assertContains(response, "Mark received")

    def test_expense_can_be_logged_by_me_but_paid_by_other_member(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "payer_id": self.member.id,
                "include_payer_in_split": "on",
                f"amount_{self.owner.id}": "50.00",
                f"amount_{self.member.id}": "50.00",
            },
        )

        self.assertEqual(response.status_code, 302)
        paid_flags = {
            row.user_id: row.paid
            for row in Contribution.objects.filter(transaction=self.transaction)
        }
        self.assertEqual(paid_flags.get(self.member.id), True)
        self.assertEqual(paid_flags.get(self.owner.id), False)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.owner, members, pair_debts)
        member_relation = next(row for row in relations if row["member"].id == self.member.id)
        self.assertEqual(member_relation["you_owe"], Decimal("50.00"))

    def test_excluding_payer_from_split_assigns_full_amount_to_others(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "exact",
                "payer_id": self.owner.id,
                f"amount_{self.owner.id}": "0.00",
                f"amount_{self.member.id}": "100.00",
            },
        )

        self.assertEqual(response.status_code, 302)
        rows = {
            row.user_id: row
            for row in Contribution.objects.filter(transaction=self.transaction)
        }
        self.assertEqual(rows[self.owner.id].amount, Decimal("0.00"))
        self.assertEqual(rows[self.owner.id].paid, True)
        self.assertEqual(rows[self.member.id].amount, Decimal("100.00"))
        self.assertEqual(rows[self.member.id].paid, False)

    def test_percentage_mode_splits_amount_by_percentages(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "percentage",
                "payer_id": self.owner.id,
                "include_payer_in_split": "on",
                f"percentage_{self.owner.id}": "25",
                f"percentage_{self.member.id}": "75",
            },
        )

        self.assertEqual(response.status_code, 302)
        rows = {
            row.user_id: row
            for row in Contribution.objects.filter(transaction=self.transaction)
        }
        self.assertEqual(rows[self.owner.id].amount, Decimal("25.00"))
        self.assertEqual(rows[self.owner.id].paid, True)
        self.assertEqual(rows[self.member.id].amount, Decimal("75.00"))
        self.assertEqual(rows[self.member.id].paid, False)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.owner, members, pair_debts)
        member_relation = next(row for row in relations if row["member"].id == self.member.id)
        self.assertEqual(member_relation["owes_you"], Decimal("75.00"))

    def test_shares_mode_splits_amount_by_weights(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("tracker:add_contribution", args=[self.transaction.transaction_hash]),
            data={
                "split_mode": "shares",
                "payer_id": self.member.id,
                "include_payer_in_split": "on",
                f"share_{self.owner.id}": "1",
                f"share_{self.member.id}": "3",
            },
        )

        self.assertEqual(response.status_code, 302)
        rows = {
            row.user_id: row
            for row in Contribution.objects.filter(transaction=self.transaction)
        }
        self.assertEqual(rows[self.owner.id].amount, Decimal("25.00"))
        self.assertEqual(rows[self.owner.id].paid, False)
        self.assertEqual(rows[self.member.id].amount, Decimal("75.00"))
        self.assertEqual(rows[self.member.id].paid, True)

        members, _, pair_debts = build_team_debt_snapshot(self.team)
        relations = build_member_relations_for_user(self.owner, members, pair_debts)
        member_relation = next(row for row in relations if row["member"].id == self.member.id)
        self.assertEqual(member_relation["you_owe"], Decimal("25.00"))
