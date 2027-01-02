import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from campus_nexus.models import (
    Announcement,
    Association,
    AssociationAdmin,
    Charge,
    Dean,
    Event,
    Fee,
    Guild,
    Member,
    Membership,
    Payment,
)
from campus_nexus.staff.workspace import CAMPUS_THEME, DARK_SURFACE, build_theme, contrast


class StaffAppTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ours = Association.objects.create(name="Law Society")
        cls.theirs = Association.objects.create(name="Chess Club")
        staff = {"password": "pw", "is_staff": True}
        cls.users = {
            "superuser": User.objects.create_superuser("root", "root@example.test", "pw"),
            "dean": User.objects.create_user("dean", **staff),
            "guild": User.objects.create_user("guild", **staff),
            "association_admin": User.objects.create_user("treasurer", **staff),
            "no_role": User.objects.create_user("newcomer", **staff),
            "student": User.objects.create_user("student", password="pw"),
        }
        Dean.objects.create(user=cls.users["dean"])
        Guild.objects.create(user=cls.users["guild"])
        AssociationAdmin.objects.create(user=cls.users["association_admin"], association=cls.ours)
        cls.our_charge = cls.bill(cls.ours, "Aisha", 1)
        cls.their_charge = cls.bill(cls.theirs, "Brian", 2)

    @classmethod
    def bill(cls, association, name, number):
        member = Member.objects.create(
            first_name=name, last_name="Kato", email=f"{name}@example.test", phone=f"+25670000000{number}",
            registration_number=f"2{number}/S/1", member_type="student",
        )
        membership = Membership.objects.create(member=member, association=association)
        fee = Fee.objects.create(association=association, fee_type="membership", amount=Decimal("30000"))
        charge, _ = Charge.objects.get_or_create(
            association=association, membership=membership, fee=fee,
            defaults={
                "purpose": "membership_fee", "title": "Annual membership", "amount_due": Decimal("30000"),
                "due_date": timezone.localdate() - timedelta(days=3),
            },
        )
        return charge

    def sign_in(self, role, **options):
        client = Client(**options)
        client.force_login(self.users[role])
        return client

    def get(self, role, name, **params):
        return self.sign_in(role).get(reverse(f"staff:{name}"), params)

    def send(self, role, name, **body):
        return self.sign_in(role).post(reverse(f"staff:{name}"), json.dumps(body), content_type="application/json")


class AccessTests(StaffAppTestCase):
    def test_signed_out_people_get_the_app_but_no_data(self):
        self.assertEqual(self.client.get("/staff/").status_code, 200)
        self.assertEqual(self.client.get(reverse("staff:session")).status_code, 401)

    def test_students_cannot_read_staff_data(self):
        for name in ("session", "dashboard", "search", "open_charges", "draft_announcement"):
            self.assertEqual(self.get("student", name).status_code, 403, name)

    def test_writes_need_a_csrf_token(self):
        client = self.sign_in("association_admin", enforce_csrf_checks=True)
        response = client.post(
            reverse("staff:record_payment"), {"charge": self.our_charge.pk, "amount": "1000"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Payment.objects.exists())

    def test_signing_in_without_a_destination_opens_the_staff_app(self):
        response = self.client.post(reverse("admin:login"), {"username": "dean", "password": "pw"})
        self.assertRedirects(response, "/staff/", fetch_redirect_response=False)


class SessionTests(StaffAppTestCase):
    def menu(self, role):
        groups = self.get(role, "session").json()["navigation"]
        return {item["label"] for group in groups for item in group["items"] + group["more"]}

    def test_each_role_is_recognised(self):
        for role in ("superuser", "dean", "guild", "association_admin"):
            self.assertEqual(self.get(role, "session").json()["role"], role)
        self.assertIsNone(self.get("no_role", "session").json()["role"])

    def test_menus_follow_permissions(self):
        self.assertIn("Payments", self.menu("superuser"))
        self.assertIn("Payments", self.menu("association_admin"))
        for role in ("dean", "guild"):
            self.assertNotIn("Payments", self.menu(role))
            self.assertNotIn("Expenses", self.menu(role))
        self.assertNotIn("Audit log", self.menu("association_admin"))

    def test_only_association_admins_get_their_association(self):
        self.assertEqual(self.get("association_admin", "session").json()["association"]["name"], "Law Society")
        self.assertIsNone(self.get("superuser", "session").json()["association"])


class DashboardTests(StaffAppTestCase):
    def data(self, role):
        response = self.get(role, "dashboard")
        self.assertEqual(response.status_code, 200)
        return response.json()["data"]

    def test_association_admin_sees_only_their_own_association(self):
        Event.objects.create(association=self.theirs, title="Theirs", description="x", venue="x", event_date=timezone.now() + timedelta(days=2))
        data = self.data("association_admin")
        self.assertEqual(data["money"]["billed"], 30000)
        self.assertEqual(data["billed_members"], {"paid": 0, "part": 0, "unpaid": 1})
        self.assertEqual([row["member"] for row in data["open_charges"]], ["Aisha Kato"])
        self.assertEqual(data["overdue_count"], 1)
        self.assertEqual(data["events"], [])

    def test_guild_gets_no_finance(self):
        text = json.dumps(self.data("guild"))
        for word in ("money", "owed", "collected", "charge", "payment"):
            self.assertNotIn(word, text)

    def test_dean_gets_totals_but_no_individual_payments(self):
        self.send("association_admin", "record_payment", charge=self.our_charge.pk, amount="12000")
        data = self.data("dean")
        self.assertEqual(data["money"]["collected"], 12000)
        self.assertEqual(data["money"]["owed"], 48000)
        self.assertNotIn("Aisha", json.dumps(data))

    def test_superuser_rates_and_waiting_work(self):
        self.send("association_admin", "record_payment", charge=self.our_charge.pk, amount="15000")
        data = self.data("superuser")
        rates = {row["name"]: row["rate"] for row in data["associations"]}
        self.assertEqual(rates, {"Law Society": 50, "Chess Club": 0})
        self.assertIn("Associations to set up", [item["title"] for item in data["waiting"]])

    def test_staff_without_a_role_get_no_figures(self):
        self.assertIsNone(self.data("no_role"))

    def test_dashboards_work_with_no_data_at_all(self):
        Association.objects.exclude(pk=self.ours.pk).delete()
        Charge.objects.all().delete()
        Member.objects.all().delete()
        for role in ("superuser", "dean", "guild", "association_admin"):
            self.data(role)


class RecordPaymentTests(StaffAppTestCase):
    def test_payment_is_saved_through_the_admin_rules(self):
        response = self.send("association_admin", "record_payment", charge=self.our_charge.pk, amount="12000")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["balance"], 18000)
        payment = Payment.objects.get()
        self.assertEqual(payment.charge, self.our_charge)
        self.assertEqual(payment.recorded_by, self.users["association_admin"])
        self.our_charge.refresh_from_db()
        self.assertEqual(self.our_charge.status, "partial")

    def test_overpayment_and_bad_amounts_are_refused(self):
        for amount in ("30001", "0", "-5", "abc", "", None):
            response = self.send("association_admin", "record_payment", charge=self.our_charge.pk, amount=amount)
            self.assertEqual(response.status_code, 400, amount)
            self.assertIn("amount_paid", response.json()["errors"])
        self.assertFalse(Payment.objects.exists())

    def test_other_associations_charges_are_refused(self):
        response = self.send("association_admin", "record_payment", charge=self.their_charge.pk, amount="1000")
        self.assertEqual(response.status_code, 400)
        listed = self.get("association_admin", "open_charges", q="Brian").json()["results"]
        self.assertEqual(listed, [])

    def test_dean_and_guild_cannot_record_payments(self):
        for role in ("dean", "guild", "no_role"):
            self.assertEqual(self.send(role, "record_payment", charge=self.our_charge.pk, amount="1").status_code, 403)
            self.assertEqual(self.get(role, "open_charges").status_code, 403)


class DraftAnnouncementTests(StaffAppTestCase):
    def test_guild_draft_is_not_published(self):
        response = self.send("guild", "draft_announcement", title="Vote", message="Soon", audience="all")
        self.assertEqual(response.status_code, 201, response.content)
        draft = Announcement.objects.get()
        self.assertFalse(draft.is_published)
        self.assertEqual(draft.posted_by, self.users["guild"])

    def test_association_admin_can_only_address_their_association(self):
        self.send("association_admin", "draft_announcement", title="Hi", message="All", audience="all")
        self.assertEqual(Announcement.objects.get().association, self.ours)

    def test_dean_cannot_write_and_missing_words_are_reported(self):
        self.assertEqual(self.send("dean", "draft_announcement", title="x", message="y", audience="all").status_code, 403)
        self.assertIn("message", self.send("guild", "draft_announcement", title="x", audience="all").json()["errors"])


class SearchTests(StaffAppTestCase):
    def test_association_admin_cannot_find_other_associations_members(self):
        self.assertEqual(self.get("association_admin", "search", q="Brian").json()["groups"], [])
        self.assertTrue(self.get("superuser", "search", q="Brian").json()["groups"])

    def test_searching_never_bills_anyone(self):
        before = Charge.objects.count()
        self.get("association_admin", "search", q="Aisha")
        self.assertEqual(Charge.objects.count(), before)


class ThemeTests(TestCase):
    def test_every_logo_colour_stays_readable(self):
        for pair in (("#ffff00", "#ffffff"), ("#488480", "#b8f080"), ("#000000", "#111111"), ("#f5bc4b", "#8e1f35"), ("#00ff00", ""), ("#3b82f6", "#64748b")):
            theme = build_theme(*pair)
            self.assertGreaterEqual(contrast("#ffffff", theme["frame"]), 12, pair)
            self.assertGreaterEqual(contrast("#ffffff", theme["field"]), 4.5, pair)
            self.assertGreaterEqual(contrast(theme["accent"], "#ffffff"), 4.5, pair)
            self.assertGreaterEqual(contrast(theme["accent"], theme["soft"]), 4.3, pair)
            for surface in ("#13151d", DARK_SURFACE, theme["soft-dark"]):
                self.assertGreaterEqual(contrast(theme["accent-dark"], surface), 4.5, pair)
            self.assertGreaterEqual(contrast("#0c0e15", theme["accent-dark"]), 4.5, pair)
            self.assertGreaterEqual(contrast(theme["hi"], theme["frame"]), 4.5, pair)
            self.assertGreaterEqual(contrast(theme["muted"], theme["field"]), 4.5, pair)

    def test_gold_and_maroon_gives_a_maroon_frame(self):
        self.assertEqual(build_theme("#f5bc4b", "#8e1f35"), build_theme("#8e1f35", "#f5bc4b"))

    def test_no_logo_uses_campus_colours(self):
        self.assertEqual(build_theme(""), CAMPUS_THEME)
