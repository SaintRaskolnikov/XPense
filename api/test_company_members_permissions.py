import json
from datetime import date
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.operations.special import RunPython
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from tracker.models import (
    CompanyDocument, CompanyFinancialRecord, CompanyMembership,
    CompanyMembershipInvitation, CompanyProfile, Project, ProjectMember,
)
from user.models import CustomUser


class CompanyMemberPermissionTests(TestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create_user(username="owner", password="password")
        self.member = CustomUser.objects.create_user(username="member", password="password")
        self.outsider = CustomUser.objects.create_user(username="outsider", password="password")
        self.profile = CompanyProfile.objects.create(owner=self.owner, display_name="Company")
        self.client.force_login(self.owner)

    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type="application/json")

    def test_manager_invitation_preserves_adjusted_permissions_and_delegation(self):
        schema = self.client.get(reverse("api:company_resource_form", args=["members"])).json()
        role = next(field for field in schema["fields"] if field["name"] == "access_role")
        manager = next(choice for choice in role["choices"] if choice["code"] == "administrator")
        self.assertEqual(manager["defaults"]["can_manage_members"], "true")
        invitation_response = self.post_json(reverse("api:company_resource_list", args=["members"]), {
            "user_identifier": self.member.username, "access_role": "administrator",
            "can_manage_members": True, "can_manage_records": False,
            "can_manage_documents": False, "can_manage_payroll": False,
            "can_manage_profile": False, "can_view_reports": False, "is_active": True,
        })
        self.assertEqual(invitation_response.status_code, 201, invitation_response.content)
        invitation = CompanyMembershipInvitation.objects.get(invited_user=self.member)
        self.client.force_login(self.member)
        response = self.post_json(reverse("api:company_invitation_respond", args=[invitation.pk]), {"action": "accept"})
        self.assertEqual(response.status_code, 200, response.content)
        membership = CompanyMembership.objects.get(profile=self.profile, user=self.member)
        self.assertTrue(membership.has_permission("can_manage_members"))
        self.assertFalse(membership.has_permission("can_manage_records"))
        self.assertFalse(membership.has_permission("can_manage_profile"))
        response = self.post_json(reverse("api:company_resource_list", args=["members"]), {
            "user_identifier": self.outsider.username, "access_role": "accountant",
            "can_view_reports": True, "is_active": True,
        })
        self.assertEqual(response.status_code, 201, response.content)

    def test_cancel_pending_invitation_prevents_acceptance(self):
        invitation = CompanyMembershipInvitation.objects.create(
            profile=self.profile, invited_user=self.member, invited_identifier=self.member.username,
            invited_by=self.owner,
        )
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.delete(reverse("api:company_invitation_cancel", args=[invitation.pk])).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.delete(reverse("api:company_invitation_cancel", args=[invitation.pk])).status_code, 204)
        self.client.force_login(self.member)
        self.assertEqual(self.post_json(reverse("api:company_invitation_respond", args=[invitation.pk]), {"action": "accept"}).status_code, 404)
        self.assertFalse(self.profile.memberships.filter(user=self.member).exists())

    def test_switch_company_does_not_change_permissions_or_allow_inactive_access(self):
        owned = CompanyProfile.objects.create(owner=self.member, display_name="Own")
        membership = CompanyMembership.objects.create(
            profile=self.profile, user=self.member, can_manage_records=False, can_manage_members=False,
        )
        self.client.force_login(self.member)
        bootstrap = self.client.get(reverse("api:bootstrap")).json()
        self.assertEqual(bootstrap["companyAccess"]["profileId"], owned.pk)
        self.assertEqual({company["id"] for company in bootstrap["companies"]}, {owned.pk, self.profile.pk})
        self.assertEqual(self.post_json(reverse("api:company_select"), {"profileId": self.profile.pk}).status_code, 200)
        self.assertEqual(self.client.get(reverse("api:bootstrap")).json()["companyAccess"]["profileId"], self.profile.pk)
        self.assertEqual(self.client.get(reverse("api:company_resource_list", args=["members"])).status_code, 404)
        self.assertEqual(self.post_json(reverse("api:company_select"), {"profileId": 999999}).status_code, 404)
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(reverse("api:bootstrap")).json()["companyAccess"]["profileId"], owned.pk)
        self.assertEqual(self.post_json(reverse("api:company_select"), {"profileId": self.profile.pk}).status_code, 404)

    def test_readonly_member_can_consult_but_cannot_write_or_take_ownership(self):
        CompanyMembership.objects.create(
            profile=self.profile, user=self.member, access_role="viewer",
            can_manage_records=False, can_manage_documents=False, can_manage_profile=False,
        )
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Consultation",
            issue_date=date.today(), total_amount=Decimal("10.00"),
        )
        document = CompanyDocument.objects.create(profile=self.profile, title="Document")
        self.client.force_login(self.member)
        for resource, item in (("records", record), ("documents", document)):
            listing = self.client.get(reverse("api:company_resource_list", args=[resource]))
            self.assertEqual(listing.status_code, 200, listing.content)
            self.assertEqual(listing.json()["bulkFields"], [])
            self.assertEqual(self.client.get(reverse("api:company_resource_detail", args=[resource, item.pk])).status_code, 200)
            self.assertEqual(self.post_json(reverse("api:company_resource_list", args=[resource]), {}).status_code, 404)
            self.assertEqual(self.client.patch(reverse("api:company_resource_detail", args=[resource, item.pk]), data="{}", content_type="application/json").status_code, 404)
        self.assertEqual(self.post_json(reverse("api:company_setup"), {}).status_code, 403)
        self.assertEqual(self.client.patch(reverse("api:company_setup"), data="{}", content_type="application/json").status_code, 403)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.owner_id, self.owner.pk)

    def test_project_editor_cannot_bypass_company_record_and_document_permissions(self):
        CompanyMembership.objects.create(
            profile=self.profile, user=self.member, can_manage_records=False, can_manage_documents=False,
        )
        project = Project.objects.create(company_profile=self.profile, name="Project")
        ProjectMember.objects.create(project=project, user=self.member, role="editor")
        self.client.force_login(self.member)
        for name in ("company_project_records", "company_project_documents"):
            response = self.post_json(reverse(f"api:{name}", args=[project.pk]), {})
            self.assertNotEqual(response.status_code, 201, response.content)
        self.assertFalse(project.financial_records.exists())
        self.assertFalse(project.company_documents.exists())
        response = self.post_json(reverse("api:company_project_taxes", args=[project.pk]), {
            "description": "Tax", "amount": "10.00", "status": "paid",
        })
        self.assertNotEqual(response.status_code, 201)
        self.assertFalse(project.taxes.exists())

    def test_manager_with_profile_permission_cannot_take_ownership(self):
        CompanyMembership.objects.create(
            profile=self.profile, user=self.member, can_manage_profile=True,
        )
        self.client.force_login(self.member)
        response = self.post_json(reverse("api:company_setup"), {
            "display_name": "Updated", "legal_form": "sociedade_por_quotas",
            "irc_regime": "Regime geral", "vat_periodicity": "quarterly",
            "monthly_document_status": "not_started",
        })
        self.assertEqual(response.status_code, 201, response.content)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.owner_id, self.owner.pk)

    def test_document_manager_cannot_change_associated_movements(self):
        CompanyMembership.objects.create(
            profile=self.profile, user=self.member, can_manage_records=False, can_manage_documents=True,
        )
        document = CompanyDocument.objects.create(profile=self.profile, title="Document")
        record = CompanyFinancialRecord.objects.create(
            profile=self.profile, record_type="income", description="Consultation",
            issue_date=date.today(), total_amount=Decimal("10.00"), document=document,
        )
        self.client.force_login(self.member)
        self.assertEqual(self.client.delete(reverse("api:company_resource_detail", args=["documents", document.pk])).status_code, 403)
        response = self.post_json(reverse("api:company_resource_bulk", args=["documents"]), {
            "item_ids": [document.pk], "bulk_delete": "1",
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.post_json(reverse("api:company_document_link", args=[document.pk]), {"record_id": record.pk}).status_code, 403)
        record.refresh_from_db()
        self.assertEqual(record.document_id, document.pk)
        self.assertTrue(CompanyDocument.objects.filter(pk=document.pk).exists())

    def test_record_manager_cannot_create_documents_by_scanning(self):
        CompanyMembership.objects.create(
            profile=self.profile, user=self.member, can_manage_records=True, can_manage_documents=False,
        )
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("api:company_receipt_scan")).status_code, 403)
        self.assertEqual(self.post_json(reverse("api:company_receipt_scan"), {}).status_code, 403)


class ManagerPermissionMigrationTests(TransactionTestCase):
    def test_existing_administrators_keep_their_effective_permissions(self):
        before = ("tracker", "0051_service_receipt_reconciliation")
        after = ("tracker", "0052_alter_companymembership_access_role_and_more")
        executor = MigrationExecutor(connection)
        executor.loader.disk_migrations[("tracker", "0063_populate_settlement_movements")].operations[0].reverse_code = RunPython.noop
        executor.migrate([before])
        old = executor.loader.project_state([before, ("user", "0011_customuser_nif")]).apps
        try:
            User = old.get_model("user", "CustomUser")
            Profile = old.get_model("tracker", "CompanyProfile")
            Membership = old.get_model("tracker", "CompanyMembership")
            Invitation = old.get_model("tracker", "CompanyMembershipInvitation")
            owner = User.objects.create(username="old-owner")
            member = User.objects.create(username="old-admin")
            invited = User.objects.create(username="old-invited-admin")
            profile = Profile.objects.create(owner_id=owner.pk, display_name="Legacy")
            membership = Membership.objects.create(
                profile_id=profile.pk, user_id=member.pk, access_role="administrator",
                can_manage_members=False, can_manage_records=False,
            )
            invitation = Invitation.objects.create(
                profile_id=profile.pk, invited_user_id=invited.pk,
                invited_identifier="old-invited-admin", access_role="administrator",
                can_manage_records=False, can_manage_profile=False,
            )
            executor = MigrationExecutor(connection)
            executor.migrate([after])
            new = executor.loader.project_state([after]).apps
            member_after = new.get_model("tracker", "CompanyMembership").objects.get(pk=membership.pk)
            invite_after = new.get_model("tracker", "CompanyMembershipInvitation").objects.get(pk=invitation.pk)
            for item in (member_after, invite_after):
                self.assertTrue(all(getattr(item, field) for field in CompanyMembership.PERMISSION_FIELDS))
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
