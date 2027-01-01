import re

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import Client, override_settings
from django.urls import reverse

from .test_staff_app import StaffAppTestCase

NEW = "Mango-tree-42"


class SignInTests(StaffAppTestCase):
    def setUp(self):
        # Counted tries live in the cache, which outlasts a test.
        cache.clear()
        self.addCleanup(cache.clear)

    def sign_in_with(self, username, password="pw", client=None):
        return (client or self.client).post(reverse("staff:sign_in"), {"username": username, "password": password})

    def test_every_role_can_sign_in_and_out(self):
        for role in ("superuser", "dean", "guild", "association_admin"):
            client = Client()
            self.assertEqual(self.sign_in_with(self.users[role].username, client=client).status_code, 200)
            self.assertEqual(client.get(reverse("staff:session")).json()["role"], role)
            self.assertEqual(client.get(reverse("staff:sign_out")).status_code, 405)
            self.assertEqual(client.post(reverse("staff:sign_out")).status_code, 200)
            self.assertEqual(client.get(reverse("staff:session")).status_code, 401)

    def test_students_and_wrong_passwords_get_the_same_answer(self):
        student = self.sign_in_with("student")
        wrong = self.sign_in_with("dean", "nope")
        self.assertEqual((student.status_code, wrong.status_code), (400, 400))
        self.assertEqual(student.json(), wrong.json())

    def test_signing_in_needs_a_csrf_token(self):
        self.assertEqual(self.sign_in_with("dean", client=Client(enforce_csrf_checks=True)).status_code, 403)

    @override_settings(ENABLE_ADMIN_LOGIN_RATE_LIMIT=True, ADMIN_LOGIN_MAX_ATTEMPTS=2, ADMIN_LOGIN_LOCKOUT_SECONDS=60)
    def test_wrong_tries_are_counted_across_both_sign_ins(self):
        self.client.post(reverse("admin:login"), {"username": "dean", "password": "nope"})
        locked = self.sign_in_with("dean", "nope")
        self.assertEqual(locked.status_code, 429)
        self.assertEqual(locked.json()["wait"], 60)
        self.assertEqual(self.sign_in_with("dean").status_code, 429)
        self.assertEqual(self.sign_in_with("guild").status_code, 200)

    @override_settings(ENABLE_ADMIN_LOGIN_RATE_LIMIT=True, ADMIN_LOGIN_MAX_ATTEMPTS=2)
    def test_signing_in_clears_the_count(self):
        for password, status in (("nope", 400), ("pw", 200), ("nope", 400)):
            self.assertEqual(self.sign_in_with("dean", password).status_code, status)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", MEMBER_PORTAL_ORIGIN="https://portal.test")
class PasswordTests(StaffAppTestCase):
    def setUp(self):
        # Counted tries live in the cache, which outlasts a test.
        cache.clear()
        self.addCleanup(cache.clear)
        User.objects.filter(username="dean").update(email="dean@example.test")
        User.objects.filter(username="student").update(email="student@example.test")

    def test_changing_a_password_keeps_the_person_signed_in(self):
        client = self.sign_in("dean")
        url = reverse("staff:change_password")
        body = {"old_password": "wrong", "new_password1": NEW, "new_password2": NEW}
        self.assertIn("old_password", client.post(url, body).json()["errors"])
        self.assertEqual(client.post(url, {**body, "old_password": "pw"}).status_code, 200)
        self.assertEqual(client.get(reverse("staff:session")).status_code, 200)
        self.assertTrue(User.objects.get(username="dean").check_password(NEW))

    def test_forgotten_password_from_email_to_sign_in(self):
        self.assertEqual(self.client.post(reverse("staff:forgot_password"), {"email": "dean@example.test"}).status_code, 200)
        uid, token = re.search(r"http://testserver/reset/([^/]+)/([^/]+)/", mail.outbox[0].body).groups()
        self.assertRedirects(
            self.client.get(f"/reset/{uid}/{token}/"), f"/staff/reset-password/{uid}/{token}", fetch_redirect_response=False
        )
        url = reverse("staff:reset_password", args=[uid, token])
        self.assertEqual(self.client.get(url).json(), {"username": "dean"})
        weak = self.client.post(url, {"new_password1": "123", "new_password2": "123"})
        self.assertIn("new_password2", weak.json()["errors"])
        saved = self.client.post(url, {"new_password1": NEW, "new_password2": NEW})
        self.assertEqual(saved.json(), {"sign_in": "/staff/"})
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"new_password1": NEW, "new_password2": NEW}).status_code, 400)
        self.assertEqual(self.client.post(reverse("staff:sign_in"), {"username": "dean", "password": NEW}).status_code, 200)

    def test_no_email_for_students_or_strangers_and_no_hint_either(self):
        for email in ("student@example.test", "nobody@example.test"):
            response = self.client.post(reverse("staff:forgot_password"), {"email": email})
            self.assertEqual((response.status_code, response.json()), (200, {}))
        self.assertEqual(mail.outbox, [])

    def test_asking_for_an_email_needs_a_csrf_token(self):
        response = Client(enforce_csrf_checks=True).post(reverse("staff:forgot_password"), {"email": "dean@example.test"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(mail.outbox, [])


class ClassicAdminTests(StaffAppTestCase):
    def go(self, role, path):
        return self.sign_in(role).get(path)

    def test_only_superusers_open_it(self):
        self.assertEqual(self.go("superuser", "/admin/").status_code, 200)
        for role in ("dean", "guild", "association_admin", "no_role", "student"):
            for path in ("/admin/", "/admin/login/", "/admin/import-export/", "/admin/password_change/"):
                self.assertRedirects(self.go(role, path), "/staff/", fetch_redirect_response=False)

    def test_old_bookmarks_open_the_same_page_in_the_staff_app(self):
        for old, new in (("payment/", "payment/"), ("payment/7/change/", "payment/7"), ("payment/add/", "payment/new")):
            self.assertRedirects(
                self.go("association_admin", f"/admin/campus_nexus/{old}"), f"/staff/{new}", fetch_redirect_response=False
            )

    def test_changes_are_refused_too(self):
        url = reverse("admin:campus_nexus_association_change", args=[self.ours.pk])
        self.sign_in("association_admin").post(url, {"name": "Changed"})
        self.ours.refresh_from_db()
        self.assertEqual(self.ours.name, "Law Society")

    def test_signed_out_people_go_to_the_staff_sign_in(self):
        self.assertRedirects(
            self.client.get("/admin/campus_nexus/member/"), "/staff/?next=%2Fadmin%2Fcampus_nexus%2Fmember%2F",
            fetch_redirect_response=False,
        )
        self.assertEqual(self.client.get("/admin/login/").status_code, 200)

    def test_signing_out_of_it_ends_in_the_staff_app(self):
        client = self.sign_in("superuser")
        self.assertRedirects(client.post(reverse("admin:logout")), "/staff/", fetch_redirect_response=False)
        self.assertEqual(client.get(reverse("staff:session")).status_code, 401)

    def test_only_superusers_are_offered_it(self):
        self.assertEqual(self.get("superuser", "session").json()["classic_admin"], "/admin/")
        self.assertIsNone(self.get("dean", "session").json()["classic_admin"])

    def test_the_site_address_opens_the_staff_app(self):
        self.assertRedirects(self.client.get("/"), "/staff/", fetch_redirect_response=False)
