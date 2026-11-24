import json

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from user.models import CustomUser, Team


class ProfileTaxIdTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="tax-user", email="tax-user@example.com", password="StrongPass123!",
        )
        self.client.force_login(self.user)

    def patch_profile(self, payload):
        return self.client.patch(reverse("api:profile"), json.dumps(payload), content_type="application/json")

    def test_tax_id_is_private_encrypted_and_can_be_updated_or_cleared(self):
        profile_url = reverse("api:profile")
        self.assertEqual(self.client.get(profile_url).json()["user"]["nif"], "")
        result = self.patch_profile({"nif": "123456789"})
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(self.client.get(profile_url).json()["user"]["nif"], "123456789")
        self.assertNotIn("nif", self.client.get(reverse("api:bootstrap")).json()["user"])
        with connection.cursor() as cursor:
            cursor.execute("SELECT nif FROM user_customuser WHERE id = %s", [self.user.pk])
            self.assertNotEqual(cursor.fetchone()[0], "123456789")
        self.assertEqual(self.patch_profile({"language": "pt"}).status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.nif, "123456789")
        self.assertEqual(self.patch_profile({"nif": ""}).status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.nif, "")

    def test_tax_id_length_is_validated_without_replacing_existing_value(self):
        self.assertEqual(self.patch_profile({"nif": "123456789"}).status_code, 200)
        result = self.patch_profile({"nif": "1" * 17})
        self.assertEqual(result.status_code, 400, result.content)
        self.assertIn("nif", result.json()["errors"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.nif, "123456789")

    def test_legacy_profile_saves_tax_id_and_displays_company_creation_link(self):
        page = self.client.get(reverse("user:edit_profile"))
        self.assertContains(page, reverse("tracker:company_create"))
        result = self.client.post(reverse("user:edit_profile"), {
            "username": self.user.username, "email": self.user.email, "language": "en", "nif": "987654321",
        })
        self.assertEqual(result.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.nif, "987654321")


class ProfileTaxIdMigrationTests(TransactionTestCase):
    def test_existing_users_gain_an_empty_tax_id(self):
        before = ("user", "0010_alter_team_team_picture")
        after = ("user", "0011_customuser_nif")
        executor = MigrationExecutor(connection)
        executor.migrate([before])
        try:
            old_user = executor.loader.project_state([before]).apps.get_model("user", "CustomUser")
            user = old_user.objects.create(username="existing-user", email="existing@example.com")
            executor = MigrationExecutor(connection)
            executor.migrate([after])
            migrated_user = executor.loader.project_state([after]).apps.get_model("user", "CustomUser").objects.get(pk=user.pk)
            self.assertEqual(migrated_user.nif, "")
            self.assertEqual(migrated_user.email, "existing@example.com")
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())


class TeamAccessControlTests(TestCase):
    def setUp(self):
        self.creator = CustomUser.objects.create_user(
            username="creator",
            email="creator@example.com",
            password="StrongPass123!",
        )
        self.member = CustomUser.objects.create_user(
            username="member",
            email="member@example.com",
            password="StrongPass123!",
        )
        self.team = Team.objects.create(
            name="Original team",
            description="Original description",
            creator=self.creator,
        )
        self.team.users.add(self.creator, self.member)

    def test_non_creator_cannot_edit_team(self):
        self.client.force_login(self.member)
        response = self.client.post(
            reverse("user:edit_team", args=[self.team.team_code]),
            {
                "name": "Changed team",
                "description": "Changed description",
            },
        )

        self.assertRedirects(response, reverse("user:teams_list"))
        self.team.refresh_from_db()
        self.assertEqual(self.team.name, "Original team")


class UserTemplateRenderTests(TestCase):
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

    def test_public_auth_pages_render(self):
        for url in [reverse("user:login"), reverse("user:register")]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_authenticated_user_pages_render(self):
        self.client.force_login(self.user)
        urls = [
            reverse("user:change_password"),
            reverse("user:edit_profile"),
            reverse("user:delete_profile"),
            reverse("user:create_team"),
            reverse("user:join_team"),
            reverse("user:teams_list"),
            reverse("user:edit_team", args=[self.team.team_code]),
            reverse("user:delete_team", args=[self.team.team_code]),
        ]

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
