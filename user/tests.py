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
