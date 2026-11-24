import json

from django.test import TestCase
from django.urls import reverse

from tracker.models import CompanyCounterparty, CompanyMembership, CompanyProfile
from user.models import CustomUser


class MultipleCompaniesTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="company-owner", password="password")
        self.client.force_login(self.user)
        self.first = CompanyProfile.objects.create(owner=self.user, display_name="First")
        self.fields = {
            "display_name": "Second", "legal_form": "sociedade_por_quotas",
            "irc_regime": "Regime geral", "vat_periodicity": "quarterly",
            "monthly_document_status": "not_started",
        }

    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type="application/json")

    def test_create_and_switch_owned_companies_keep_data_separate(self):
        self.assertIsNone(self.client.get(reverse("api:company_create")).json()["profile"])
        response = self.post_json(reverse("api:company_create"), self.fields)
        self.assertEqual(response.status_code, 201, response.content)
        second = CompanyProfile.objects.get(pk=response.json()["profile"]["id"])
        self.assertEqual(second.owner, self.user)
        self.first.refresh_from_db()
        self.assertEqual(self.first.display_name, "First")
        self.assertEqual(self.client.get(reverse("api:bootstrap")).json()["companyAccess"]["profileId"], second.pk)
        first_entity = CompanyCounterparty.objects.create(profile=self.first, name="First customer", kind="customer")
        second_entity = CompanyCounterparty.objects.create(profile=second, name="Second customer", kind="customer")

        services_url = reverse("api:company_services")
        self.assertEqual([c["id"] for c in self.client.get(services_url).json()["counterparties"]], [second_entity.pk])
        self.assertEqual(self.post_json(reverse("api:company_select"), {"profileId": self.first.pk}).status_code, 200)
        self.assertEqual(self.client.get(reverse("api:bootstrap")).json()["companyAccess"]["profileId"], self.first.pk)
        self.assertEqual([c["id"] for c in self.client.get(services_url).json()["counterparties"]], [first_entity.pk])
        self.assertEqual(self.post_json(services_url, {
            "counterparty": second_entity.pk, "service_date": "2025-01-03",
            "procedures": [{"description": "Work", "expected_amount": None}],
        }).status_code, 400)
        self.assertEqual({c["id"] for c in self.client.get(reverse("api:bootstrap")).json()["companies"]}, {self.first.pk, second.pk})

    def test_create_validation_does_not_change_selected_company(self):
        response = self.post_json(reverse("api:company_create"), {"display_name": ""})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CompanyProfile.objects.filter(owner=self.user).count(), 1)
        self.assertEqual(self.client.get(reverse("api:bootstrap")).json()["companyAccess"]["profileId"], self.first.pk)

    def test_member_can_create_company_without_editing_existing_company(self):
        other = CustomUser.objects.create_user(username="other", password="password")
        shared = CompanyProfile.objects.create(owner=other, display_name="Shared")
        CompanyMembership.objects.create(profile=shared, user=self.user, can_manage_profile=False)
        self.assertEqual(self.post_json(reverse("api:company_select"), {"profileId": shared.pk}).status_code, 200)
        self.assertEqual(self.post_json(reverse("api:company_setup"), self.fields).status_code, 403)
        response = self.post_json(reverse("api:company_create"), self.fields)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.client.get(reverse("api:bootstrap")).json()["companyAccess"]["profileId"], response.json()["profile"]["id"])
        shared.refresh_from_db()
        self.assertEqual(shared.display_name, "Shared")
        self.assertEqual(shared.owner, other)
