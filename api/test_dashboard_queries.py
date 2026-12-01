import json
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.timezone import localdate

from tracker.models import (
    CompanyActivity,
    CompanyBankAccount,
    CompanyBankStatementLine,
    CompanyDocument,
    CompanyFinancialRecord,
    CompanyMembership,
    CompanyObligationAlertDismissal,
    CompanyProfile,
    CompanyTaxObligation,
    Project,
)
from user.models import CustomUser


class CompanyDashboardQueryTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="dashboard-owner", password="test-pass")
        self.profile = CompanyProfile.objects.create(owner=self.user, display_name="Company")
        self.project = Project.objects.create(company_profile=self.profile, name="Project")
        self.document = CompanyDocument.objects.create(profile=self.profile, title="Invoice", source_url="https://example.com/invoice")
        self.account = CompanyBankAccount.objects.create(profile=self.profile, label="Main", current_balance=Decimal("42.00"))
        CompanyBankStatementLine.objects.create(
            profile=self.profile, transaction_date=localdate(), label="Unmatched", amount=Decimal("2.00"),
            import_fingerprint="unmatched",
        )
        self.client.force_login(self.user)

    def add_preview_rows(self, index):
        today = localdate()
        obligation = CompanyTaxObligation.objects.create(
            profile=self.profile, obligation_type="vat", title=f"Tax {index}",
            due_date=today, estimated_amount=Decimal("10.00"),
        )
        payment = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="tax", description=f"Tax payment {index}",
            issue_date=today, total_amount=Decimal("10.00"), document=self.document,
            calculation_source="tax_obligation", calculation_source_id=obligation.pk,
        )
        CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="expense", description=f"Expense {index}",
            issue_date=today, total_amount=Decimal("20.00"), project=self.project,
            is_scheduled=True, scheduled_for=today, payment_status="unpaid",
        )
        CompanyActivity.objects.create(
            profile=self.profile, assigned_to=self.user, target_type="record", target_id=index + 1,
            summary=f"Activity {index}", due_date=today - timedelta(days=1), dedupe_key=f"activity-{index}",
        )
        return obligation, payment

    def get_overview(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("api:company_overview"))
        self.assertEqual(response.status_code, 200)
        return response.json(), len(queries)

    def test_preview_queries_are_bounded_and_counts_are_scoped(self):
        obligation, payment = self.add_preview_rows(0)
        CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="tax", description="Cancelled payment",
            issue_date=localdate(), total_amount=Decimal("10.00"),
            calculation_source="tax_obligation", calculation_source_id=obligation.pk, payment_status="cancelled",
        )
        _, initial_queries = self.get_overview()
        for index in range(1, 6):
            self.add_preview_rows(index)
        other_user = CustomUser.objects.create_user(username="other-owner", password="test-pass")
        other_profile = CompanyProfile.objects.create(owner=other_user, display_name="Other")
        CompanyFinancialRecord.objects.create(
            profile=other_profile, record_type="expense", description="Other",
            issue_date=localdate(), total_amount=Decimal("5.00"),
        )

        payload, queries = self.get_overview()
        self.assertEqual(queries, initial_queries)
        self.assertLessEqual(queries, 30)
        counts = {resource["slug"]: resource["count"] for resource in payload["resources"]}
        self.assertEqual(counts["records"], 13)
        self.assertEqual(counts["documents"], 1)
        self.assertEqual(counts["bank-accounts"], 1)
        self.assertEqual(counts["employees"], 0)
        self.assertEqual(payload["stats"][0]["value"], "42.00")
        self.assertEqual(payload["alerts"]["missingDocumentsCount"], 6)
        self.assertEqual(payload["alerts"]["scheduledRecordsCount"], 6)
        self.assertEqual(payload["alerts"]["activityLateCount"], 6)
        self.assertEqual(payload["alerts"]["toReconcileCount"], 1)
        self.assertTrue(all(activity["assignedTo"] == self.user.username for activity in payload["activityPreview"]))
        self.assertTrue(all(record["projectName"] == "Project" for record in payload["scheduledRecords"]))
        entry = next(item for item in payload["alerts"]["criticalObligations"] if item["id"] == obligation.pk)
        self.assertEqual(entry["paymentRecordId"], payment.pk)
        entry = next(item for item in payload["upcomingObligations"] if item["id"] == obligation.pk)
        self.assertEqual(entry["paymentRecordId"], payment.pk)

    def test_batched_counts_keep_dashboard_filters(self):
        today = localdate()
        self.add_preview_rows(0)
        for status, source in (("paid", ""), ("cancelled", ""), ("unpaid", "mileage")):
            CompanyFinancialRecord.objects.create(
                profile=self.profile, record_type="expense", description=f"{status} {source}",
                issue_date=today, total_amount=Decimal("3.00"), document=self.document,
                payment_status=status, calculation_source=source, is_scheduled=True,
            )
        CompanyBankStatementLine.objects.create(
            profile=self.profile, transaction_date=today, label="Matched", amount=Decimal("2.00"),
            import_fingerprint="matched", status="matched",
        )
        CompanyActivity.objects.create(
            profile=self.profile, target_type="record", target_id=2,
            summary="Due today", due_date=today, dedupe_key="due",
        )
        CompanyActivity.objects.create(
            profile=self.profile, target_type="record", target_id=3,
            summary="Done", due_date=today - timedelta(days=1), dedupe_key="done", status="done",
        )
        obligation = CompanyTaxObligation.objects.create(
            profile=self.profile, obligation_type="vat", title="Unpaid", due_date=today,
        )

        payload, _ = self.get_overview()
        alerts = payload["alerts"]
        self.assertEqual(alerts["scheduledRecordsCount"], 1)
        self.assertEqual(alerts["activityLateCount"], 1)
        self.assertEqual(alerts["activityDueCount"], 1)
        self.assertEqual(alerts["toReconcileCount"], 1)
        item = next(item for item in payload["upcomingObligations"] if item["id"] == obligation.pk)
        self.assertIsNone(item["paymentRecordId"])
        self.assertEqual(item["paymentRecordUrl"], "")

    def test_limited_member_only_gets_authorized_resources(self):
        member = CustomUser.objects.create_user(username="dashboard-member", password="test-pass")
        CompanyMembership.objects.create(
            profile=self.profile, user=member, access_role=CompanyMembership.ROLE_VIEWER,
            can_manage_records=False, can_manage_documents=False,
        )
        self.add_preview_rows(0)
        self.client.force_login(member)
        payload, queries = self.get_overview()
        self.assertLessEqual(queries, 32)
        self.assertEqual({item["slug"] for item in payload["resources"]}, {"records", "documents"})
        self.assertFalse(payload["profile"]["access"]["canManageRecords"])
        self.assertIsNone(payload["serviceReceivables"])
        self.assertEqual(payload["alerts"]["employeeBalances"], [])
        summary = self.client.get(reverse("api:company_overview"), {"summary": "1"}).json()
        self.assertIsNone(summary["serviceActions"])
        self.assertEqual(summary["mileageDebts"], [])

    def test_deadline_alert_dismissal_is_personal_and_returns_for_changed_due_date(self):
        obligation = CompanyTaxObligation.objects.create(
            profile=self.profile, obligation_type="vat", title="Urgent", due_date=localdate(),
        )
        member = CustomUser.objects.create_user(username="deadline-viewer", password="test-pass")
        CompanyMembership.objects.create(
            profile=self.profile, user=member, access_role=CompanyMembership.ROLE_VIEWER,
            can_manage_records=False, can_manage_documents=False,
        )
        overview = reverse("api:company_overview")
        dismiss = reverse("api:company_obligation_alert_dismiss", args=[obligation.pk])
        payload = {"due_date": obligation.due_date.isoformat()}

        def alerts(summary=False):
            response = self.client.get(overview, {"summary": "1"} if summary else {})
            self.assertEqual(response.status_code, 200)
            return response.json()["alerts"]["criticalObligations"]

        self.assertIn(obligation.pk, [item["id"] for item in alerts(True)])
        self.assertEqual(self.client.post(dismiss, json.dumps(payload), content_type="application/json").status_code, 204)
        self.assertEqual(self.client.post(dismiss, json.dumps(payload), content_type="application/json").status_code, 204)
        self.assertNotIn(obligation.pk, [item["id"] for item in alerts(True)])
        self.assertNotIn(obligation.pk, [item["id"] for item in alerts()])
        full = self.client.get(overview).json()
        self.assertIn(obligation.pk, [item["id"] for item in full["upcomingObligations"]])
        obligation.refresh_from_db()
        self.assertEqual(obligation.status, "pending")
        self.assertEqual(CompanyObligationAlertDismissal.objects.filter(obligation=obligation).count(), 1)

        self.client.force_login(member)
        self.assertIn(obligation.pk, [item["id"] for item in alerts(True)])
        legacy = self.client.post(reverse("tracker:company_dismiss_obligation_alert", args=[obligation.pk]), payload)
        self.assertEqual(legacy.status_code, 302)
        self.assertNotIn(obligation.pk, [item["id"] for item in alerts(True)])
        legacy_dashboard = self.client.get(reverse("tracker:company_dashboard"))
        self.assertNotIn(obligation.pk, [item.pk for item in legacy_dashboard.context["critical_obligations"]])
        self.assertEqual(CompanyObligationAlertDismissal.objects.filter(obligation=obligation).count(), 2)

        obligation.title = "Renamed"
        obligation.save(update_fields=["title"])
        self.assertNotIn(obligation.pk, [item["id"] for item in alerts(True)])
        obligation.due_date += timedelta(days=1)
        obligation.save(update_fields=["due_date"])
        self.assertIn(obligation.pk, [item["id"] for item in alerts(True)])
        self.assertEqual(self.client.post(dismiss, json.dumps(payload), content_type="application/json").status_code, 409)
        self.assertFalse(CompanyObligationAlertDismissal.objects.filter(obligation=obligation).exists())
        self.client.force_login(self.user)
        self.assertIn(obligation.pk, [item["id"] for item in alerts(True)])
        obligation.due_date -= timedelta(days=1)
        obligation.save(update_fields=["due_date"])
        self.assertIn(obligation.pk, [item["id"] for item in alerts(True)])

    def test_dismissal_rejects_other_company_and_reveals_next_alert(self):
        obligations = [
            CompanyTaxObligation.objects.create(
                profile=self.profile, obligation_type="vat", title=f"Urgent {index}",
                due_date=localdate() + timedelta(days=index),
            )
            for index in range(4)
        ]
        overview = reverse("api:company_overview")
        summary = self.client.get(overview, {"summary": "1"}).json()
        self.assertEqual([item["id"] for item in summary["alerts"]["criticalObligations"]], [item.pk for item in obligations[:3]])
        other = CustomUser.objects.create_user(username="other-deadline-user", password="test-pass")
        other_profile = CompanyProfile.objects.create(owner=other, display_name="Other company")
        foreign = CompanyTaxObligation.objects.create(
            profile=other_profile, obligation_type="vat", title="Foreign", due_date=localdate(),
        )
        payload = json.dumps({"due_date": localdate().isoformat()})
        self.assertEqual(self.client.post(reverse("api:company_obligation_alert_dismiss", args=[foreign.pk]), payload, content_type="application/json").status_code, 404)
        self.assertFalse(CompanyObligationAlertDismissal.objects.filter(obligation=foreign).exists())
        self.assertEqual(self.client.post(reverse("api:company_obligation_alert_dismiss", args=[obligations[0].pk]), payload, content_type="application/json").status_code, 204)
        summary = self.client.get(overview, {"summary": "1"}).json()
        self.assertEqual([item["id"] for item in summary["alerts"]["criticalObligations"]], [item.pk for item in obligations[1:]])
