from django.test import TestCase
from django.urls import reverse

from user.models import CustomUser, Team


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
