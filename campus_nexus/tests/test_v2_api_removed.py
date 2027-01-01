from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from campus_nexus.models import Member

REMOVED = (
    "faculties", "courses", "associations", "members", "events", "cabinets",
    "cabinet-members", "payments", "memberships", "fees", "feedbacks",
)


class V2DataApiRemovedTests(APITestCase):
    """The member portal uses /api/v1/. The old v2 data endpoints must not come back."""

    def test_no_account_can_reach_the_removed_endpoints(self):
        users = get_user_model()
        member_user = users.objects.create_user("portal.member")
        member = Member.objects.create(
            user=member_user, first_name="Portal", last_name="Member", email="portal@example.com",
            phone="+256700123456", registration_number="REM001", member_type="student",
        )
        root = users.objects.create_superuser("root", "root@example.com", "StrongPass123!")

        for user in (member_user, root):
            token = RefreshToken.for_user(user).access_token
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
            for name in REMOVED:
                for url in (f"/api/v2/campus_nexus/{name}/", f"/api/v2/campus_nexus/{name}/{member.pk}/"):
                    for method in ("get", "post", "patch", "delete"):
                        with self.subTest(user=user.username, url=url, method=method):
                            self.assertEqual(getattr(self.client, method)(url).status_code, 404)

        self.assertTrue(Member.objects.filter(pk=member.pk).exists())
