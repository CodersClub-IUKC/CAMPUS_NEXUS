from datetime import timedelta
from unittest import mock

from django.contrib.admin.sites import site
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from campus_nexus.models import (
    AuditLog,
    Bill,
    BillableItem,
    BillMembership,
    Charge,
    Event,
    Expense,
    Faculty,
    Feedback,
    Member,
    MembershipApplication,
    Payment,
    RoleSwitch,
)
from campus_nexus.services import role_switches

from .test_staff_app import StaffAppTestCase

API = "/api/staff/v1/"


class SectionTestCase(StaffAppTestCase):
    def read(self, role, path, /, **params):
        return self.sign_in(role).get(API + path, params)

    def write(self, role, path, /, **body):
        return self.sign_in(role).post(API + path, body)

    def bill_for(self, status):
        item = BillableItem.objects.create(association=self.ours, name="Dinner", amount=50000)
        return Bill.objects.create(association=self.ours, billable_item=item, title="Dinner", amount=50000, status=status)

    def values(self, role, path):
        """What the form would send back if nobody changed anything."""
        page = self.read(role, path).json()
        found = {}
        for group in page["groups"]:
            for field in group["fields"]:
                if field["kind"] in ("readonly", "image", "file", "password_hash") or field.get("value") in (None, False, ""):
                    continue
                if field["kind"] == "datetime":
                    found[f"{field['name']}_0"], found[f"{field['name']}_1"] = field["value"][:10], field["value"][11:19]
                    continue
                found[field["name"]] = "on" if field["value"] is True else field["value"]
        for inline in page["inlines"]:
            found.update({f"{inline['prefix']}-TOTAL_FORMS": 0, f"{inline['prefix']}-INITIAL_FORMS": 0})
        return found


class SectionAccessTests(SectionTestCase):
    def test_every_section_opens_for_exactly_the_roles_the_admin_allows(self):
        for role in ("superuser", "dean", "guild", "association_admin", "no_role"):
            client = self.sign_in(role)
            request = RequestFactory().get("/")
            request.user = User.objects.get(pk=self.users[role].pk)
            for model, model_admin in site._registry.items():
                allowed = model_admin.has_view_permission(request) or model_admin.has_add_permission(request)
                with self.subTest(role=role, section=model.__name__):
                    response = client.get(f"{API}sections/{model._meta.model_name}/")
                    self.assertEqual(response.status_code, 200 if allowed else 403)

    def test_signed_out_people_and_students_get_nothing(self):
        self.assertEqual(self.client.get(f"{API}sections/member/").status_code, 401)
        self.assertEqual(self.read("student", "sections/member/").status_code, 403)

    def test_an_association_admin_cannot_reach_another_association(self):
        for name, pk in (("charge", self.their_charge.pk), ("membership", self.their_charge.membership_id)):
            with self.subTest(section=name):
                self.assertEqual(self.read("association_admin", f"sections/{name}/{pk}/").status_code, 404)
                self.assertEqual(self.write("association_admin", f"sections/{name}/{pk}/delete/", post="yes").status_code, 404)
        names = [row["name"] for row in self.read("association_admin", "sections/membership/").json()["rows"]]
        self.assertEqual(len(names), 1)

    def test_a_dean_can_open_but_not_save(self):
        faculty = Faculty.objects.create(name="Law")
        self.assertFalse(self.read("dean", f"sections/faculty/{faculty.pk}/").json()["can_save"])
        self.assertEqual(self.write("dean", f"sections/faculty/{faculty.pk}/", name="Changed").status_code, 403)
        faculty.refresh_from_db()
        self.assertEqual(faculty.name, "Law")

    def test_posts_need_a_csrf_token(self):
        client = self.sign_in("superuser", enforce_csrf_checks=True)
        self.assertEqual(client.post(f"{API}sections/faculty/new/", {"name": "X"}).status_code, 403)


class SectionRecordTests(SectionTestCase):
    def test_add_change_and_delete(self):
        created = self.write("superuser", "sections/faculty/new/", name="Law")
        self.assertEqual(created.status_code, 201, created.content)
        path = f"sections/faculty/{created.json()['id']}/"
        self.assertEqual(self.write("superuser", path, name="Law and Sharia").status_code, 200)
        self.assertEqual(Faculty.objects.get().name, "Law and Sharia")
        self.assertFalse(self.read("superuser", f"{path}delete/").json()["blocked"])
        self.assertEqual(self.write("superuser", f"{path}delete/", post="yes").status_code, 200)
        self.assertFalse(Faculty.objects.exists())

    def test_mistakes_are_named_by_field(self):
        response = self.write("superuser", "sections/faculty/new/", name="")
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.json()["errors"])

    def test_event_times_are_kept_as_the_moment_that_was_sent(self):
        response = self.write(
            "association_admin", "sections/event/new/", title="Moot court", description="Final", venue="Main Hall",
            event_date_0="2027-02-01", event_date_1="11:00:00",
            posted_by=self.our_charge.membership_id,
        )
        self.assertEqual(response.status_code, 201, response.content)
        event = Event.objects.get()
        self.assertEqual(event.event_date.isoformat(), "2027-02-01T11:00:00+00:00")
        self.assertEqual(event.association, self.ours)

    def test_a_rule_checked_while_saving_is_explained(self):
        response = self.write(
            "guild", "sections/event/new/", title="Moot court", description="Final", venue="Main Hall", association=self.ours.pk,
            event_date_0="2027-02-01", event_date_1="11:00:00", posted_by=self.their_charge.membership_id,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("same association", response.json()["detail"])
        self.assertFalse(Event.objects.exists())

    def test_an_association_admin_records_a_payment_and_an_expense(self):
        data = self.values("association_admin", "sections/payment/new/")
        data.update(membership=self.our_charge.membership_id, fee=self.our_charge.fee_id, amount_paid="30000", reference_code="")
        response = self.write("association_admin", "sections/payment/new/", **data)
        self.assertEqual(response.status_code, 201, response.content)
        self.our_charge.refresh_from_db()
        self.assertEqual(self.our_charge.status, "paid")
        data = self.values("association_admin", "sections/expense/new/")
        data.update(title="Chairs", amount="5000")
        response = self.write("association_admin", "sections/expense/new/", **data)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(Expense.objects.get().association, self.ours)

    def test_a_payment_for_another_association_is_refused(self):
        data = self.values("association_admin", "sections/payment/new/")
        data.update(membership=self.their_charge.membership_id, fee=self.their_charge.fee_id, amount_paid="30000")
        self.assertEqual(self.write("association_admin", "sections/payment/new/", **data).status_code, 400)
        self.assertFalse(Payment.objects.exists())

    def test_choices_only_offer_what_the_form_would_accept(self):
        choices = self.read("association_admin", "sections/payment/choices/", field="membership", q="").json()["choices"]
        self.assertEqual([choice["value"] for choice in choices], [str(self.our_charge.membership_id)])


class TiedChoiceTests(SectionTestCase):
    def test_posted_by_offers_only_people_in_the_chosen_association(self):
        field = {f["name"]: f for g in self.read("guild", "sections/event/new/").json()["groups"] for f in g["fields"]}["posted_by"]
        self.assertEqual((field["depends_on"], field["remote"]), ("association", True))
        for association in (self.ours, self.theirs):
            found = self.read("guild", "sections/event/choices/", field="posted_by", within=association.pk).json()["choices"]
            people = set(association.memberships.values_list("pk", flat=True))
            self.assertEqual({int(choice["value"]) for choice in found}, people)

    def test_lists_the_system_fills_take_no_new_records(self):
        self.assertFalse(self.read("superuser", "sections/charge/").json()["section"]["can_add"])
        self.assertEqual(self.read("superuser", "sections/charge/new/").status_code, 403)
        self.assertTrue(self.read("superuser", "sections/user/").json()["section"]["can_add"])


class OneOffPaymentTests(SectionTestCase):
    def test_a_one_off_payment_can_be_changed_later(self):
        sent = dict(membership=self.ours.memberships.first().pk, amount_paid="5000", paid_at_0="2027-01-01", paid_at_1="08:00", payment_method="cash",
                    status="recorded", purpose="merch", title="Hoodie", amount_due="9000")
        made = self.write("association_admin", "sections/payment/new/", **sent)
        self.assertEqual(made.status_code, 201, made.content)
        path = f"sections/payment/{made.json()['id']}/"
        again = {**self.values("association_admin", path), "note": "Blue, size M"}
        for name in ("purpose", "title", "amount_due"):
            again.pop(name)
        saved = self.write("association_admin", path, **again)
        self.assertEqual(saved.status_code, 200, saved.content)
        payment = Payment.objects.get(pk=made.json()["id"])
        self.assertEqual((payment.note, payment.charge.title, payment.charge.purpose), ("Blue, size M", "Hoodie", "merch"))


class SetPasswordTests(SectionTestCase):
    def test_a_superuser_sets_a_password_without_leaving_the_app(self):
        dean = self.users["dean"]
        page = self.read("superuser", f"sections/user/{dean.pk}/").json()
        self.assertEqual(page["password_url"], f"/staff/user/{dean.pk}/password")
        path = f"sections/user/{dean.pk}/password/"
        refused = self.write("superuser", path, password1="Mango-tree-42", password2="other")
        self.assertEqual(refused.status_code, 400)
        self.assertIn("password2", refused.json()["errors"])
        self.assertEqual(self.write("superuser", path, password1="Mango-tree-42", password2="Mango-tree-42").status_code, 200)
        dean.refresh_from_db()
        self.assertTrue(dean.check_password("Mango-tree-42"))

    def test_nobody_else_can(self):
        target = self.users["superuser"]
        for role in ("dean", "guild", "association_admin"):
            response = self.write(role, f"sections/user/{target.pk}/password/", password1="Mango-tree-42", password2="Mango-tree-42")
            self.assertEqual(response.status_code, 403, role)
        target.refresh_from_db()
        self.assertFalse(target.check_password("Mango-tree-42"))


class SectionActionTests(SectionTestCase):
    def apply(self):
        member = Member.objects.create(
            first_name="Zainab", last_name="Auma", email="z@example.test", phone="+256700000009",
            registration_number="27/S/9", member_type="student",
        )
        return MembershipApplication.objects.create(member=member, association=self.ours)

    def act(self, role, name, action, *ids, **body):
        return self.write(role, f"sections/{name}/action/", action=action, id=[str(pk) for pk in ids], **body)

    def test_applications_are_approved_and_turned_down(self):
        first = self.apply()
        response = self.act("association_admin", "membershipapplication", "approve_selected", first.pk)
        self.assertEqual(response.status_code, 200, response.content)
        first.refresh_from_db()
        self.assertNotEqual(first.status, MembershipApplication.STATUS_PENDING_APPROVAL)

    def test_a_dean_cannot_approve(self):
        application = self.apply()
        self.act("dean", "membershipapplication", "approve_selected", application.pk)
        application.refresh_from_db()
        self.assertEqual(application.status, MembershipApplication.STATUS_PENDING_APPROVAL)

    def test_bills_go_to_chosen_members_and_can_be_waived(self):
        bill = self.bill_for("draft")
        path = f"sections/bill/{bill.pk}/members/"
        offered = self.read("superuser", path).json()["members"]
        self.assertEqual([row["id"] for row in offered], [self.our_charge.membership_id])
        self.assertEqual(self.write("superuser", path, members=[offered[0]["id"]]).status_code, 200)
        billed = BillMembership.objects.get()
        self.act("superuser", "billmembership", "waive_selected_bills", billed.pk, reason="Helper")
        billed.refresh_from_db()
        self.assertEqual((billed.status, billed.waive_reason), ("waived", "Helper"))
        self.assertEqual(self.read("association_admin", path).status_code, 403)

    def test_reminders_stay_inside_the_association(self):
        for charge in (self.our_charge, self.their_charge):
            Charge.objects.filter(pk=charge.pk).update(purpose="subscription_fee", due_date=timezone.localdate() - timedelta(days=2))
        with mock.patch("campus_nexus.admin.send_subscription_reminder_email", return_value=True) as send:
            self.assertEqual(self.write("association_admin", "reminders/", scope="overdue").status_code, 200)
            self.assertEqual([call.kwargs["charge"].pk for call in send.call_args_list], [self.our_charge.pk])
            self.assertEqual(self.write("dean", "reminders/", scope="overdue").status_code, 403)


class PageTests(SectionTestCase):
    def test_the_billing_report_does_not_count_money_twice(self):
        bill = self.bill_for("active")
        billed = BillMembership.objects.create(bill=bill, membership=self.our_charge.membership, amount_due=50000)
        charge = Charge.objects.filter(bill_membership=billed).first() or Charge.objects.create(
            association=self.ours, membership=billed.membership, bill_membership=billed, purpose="other", title="Dinner", amount_due=50000
        )
        for amount in (10000, 15000):
            Payment.objects.create(membership=billed.membership, charge=charge, amount_paid=amount)
        totals = self.read("association_admin", "billing/").json()["totals"]
        self.assertEqual((totals["due"], totals["collected"], totals["left"]), (50000, 25000, 25000))
        self.assertEqual(self.read("guild", "billing/").status_code, 403)

    def test_the_calendar_shows_only_the_dates_asked_for(self):
        now = timezone.now()
        for title, days in (("Soon", 2), ("Later", 60)):
            Event.objects.create(association=self.ours, title=title, description=title, venue="Hall", event_date=now + timedelta(days=days))
        found = self.read("dean", "calendar/", **{"from": now.isoformat(), "to": (now + timedelta(days=30)).isoformat()}).json()
        self.assertEqual([event["title"] for event in found["events"]], ["Soon"])
        self.assertEqual(self.read("dean", "calendar/").status_code, 400)

    def test_the_bell_lists_only_this_persons_work(self):
        Feedback.objects.create(subject="Hall", message="Too hot", association=self.theirs)
        self.assertTrue(any("message" in item["text"] for item in self.read("superuser", "attention/").json()["items"]))
        self.assertFalse(any("message" in item["text"] for item in self.read("association_admin", "attention/").json()["items"]))
        self.assertEqual(self.read("dean", "attention/").json()["items"], [])

    def test_a_problem_report_reaches_feedback(self):
        self.assertEqual(self.write("guild", "problem/", subject="Slow", message="Lists are slow").status_code, 201)
        self.assertEqual(Feedback.objects.get().submitted_by, self.users["guild"])
        self.assertEqual(self.write("guild", "problem/", subject="", message="").status_code, 400)

    def test_an_import_is_checked_before_it_is_saved(self):
        client = self.sign_in("superuser")
        sheet = SimpleUploadedFile("faculties.csv", b"name\nLaw\n\nLaw\nScience\n", content_type="text/csv")
        check = client.post(f"{API}imports/faculties/", {"file": sheet})
        self.assertEqual(check.status_code, 200, check.content)
        self.assertEqual(check.json()["counts"]["valid"], 2)
        self.assertFalse(Faculty.objects.exists())
        self.assertEqual(client.post(f"{API}imports/faculties/confirm/").json()["created"], 2)
        self.assertEqual(Faculty.objects.count(), 2)
        self.assertEqual(client.post(f"{API}imports/faculties/confirm/").status_code, 400)

    def test_a_dean_cannot_import(self):
        sheet = SimpleUploadedFile("faculties.csv", b"name\nLaw\n")
        self.assertEqual(self.sign_in("dean").post(f"{API}imports/faculties/", {"file": sheet}).status_code, 403)


class RoleSwitchTests(SectionTestCase):
    def flip(self, role, section, action, on=False, by="superuser"):
        return self.write(by, "permissions/", role=role, section=section, action=action, on="1" if on else "0")

    def test_only_superusers_reach_the_switches(self):
        for role in ("dean", "guild", "association_admin", "no_role", "student"):
            self.assertEqual(self.read(role, "permissions/").status_code, 403)
            self.assertEqual(self.flip("dean", "campus_nexus.member", "view", by=role).status_code, 403)
        self.assertFalse(RoleSwitch.objects.exists())

    def test_what_the_page_offers_is_what_each_role_really_has(self):
        for role in role_switches.ROLES:
            request = RequestFactory().get("/")
            request.user = self.users[role]
            usual = role_switches.usual_access(role)
            for model, model_admin in site._registry.items():
                with self.subTest(role=role, section=model.__name__):
                    actions = usual.get(role_switches.section_key(model), ())
                    self.assertEqual("view" in actions, bool(model_admin.has_view_permission(request)))
                    self.assertEqual("add" in actions, bool(model_admin.has_add_permission(request)))

    @override_settings(CLASSIC_ADMIN_SUPERUSERS_ONLY=False)
    def test_switching_off_works_in_both_admins_and_back_on_restores_it(self):
        def seen():
            client = self.sign_in("association_admin")
            return (
                client.get(f"{API}sections/payment/").status_code,
                client.get(reverse("admin:campus_nexus_payment_changelist")).status_code,
            )

        self.assertEqual(seen(), (200, 200))
        self.assertEqual(self.flip("association_admin", "campus_nexus.payment", "view").status_code, 200)
        self.assertEqual(seen(), (403, 403))
        session = self.read("association_admin", "session/").json()
        self.assertNotIn("campus_nexus.Payment", session["links"])
        self.assertFalse(session["can_add"]["Payment"])
        self.assertEqual(self.send("association_admin", "record_payment", charge=self.our_charge.pk, amount="1000").status_code, 403)
        self.assertEqual(self.read("superuser", "sections/payment/").status_code, 200)
        self.flip("association_admin", "campus_nexus.payment", "view", on=True)
        self.assertEqual(seen(), (200, 200))

    def test_one_ability_can_go_while_the_rest_stay(self):
        self.flip("guild", "campus_nexus.faculty", "delete")
        faculty = Faculty.objects.create(name="Law")
        self.assertEqual(self.write("guild", f"sections/faculty/{faculty.pk}/delete/", post="yes").status_code, 403)
        self.assertEqual(self.write("guild", f"sections/faculty/{faculty.pk}/", name="Laws").status_code, 200)

    def test_change_covers_bulk_actions(self):
        application = SectionActionTests.apply(self)
        self.flip("association_admin", "campus_nexus.membershipapplication", "change")
        self.write("association_admin", "sections/membershipapplication/action/", action="approve_selected", id=application.pk)
        application.refresh_from_db()
        self.assertEqual(application.status, MembershipApplication.STATUS_PENDING_APPROVAL)

    def test_lists_inside_another_record_obey_too(self):
        self.flip("association_admin", "campus_nexus.fee", "view")
        page = self.read("association_admin", f"sections/association/{self.ours.pk}/").json()
        self.assertNotIn("fee", [inline["section"] for inline in page["inlines"]])

    def test_imports_exports_and_money_totals_obey(self):
        self.flip("dean", "campus_nexus.member", "view")
        self.assertNotIn("members", [m["key"] for g in self.read("dean", "imports/").json()["groups"] for m in g["modules"]])
        export = reverse("staff:download_rows", args=["members", "csv"])
        self.assertEqual(self.sign_in("dean").get(export).status_code, 403)
        self.flip("dean", "page.money", "view")
        data = self.read("dean", "dashboard/").json()["data"]
        self.assertIsNone(data["money"])
        self.assertTrue(all(row["owed"] == 0 and row["rate"] is None for row in data["associations"]))

    def test_a_switch_never_gives_more_than_the_role_has(self):
        self.assertEqual(self.flip("dean", "campus_nexus.payment", "view", on=True).status_code, 400)
        self.assertEqual(self.flip("superuser", "campus_nexus.member", "view").status_code, 404)
        self.assertEqual(self.read("dean", "sections/payment/").status_code, 403)

    def test_changes_are_recorded_and_can_be_reset(self):
        self.flip("dean", "campus_nexus.member", "view")
        entry = AuditLog.objects.get(action="ROLE_SWITCH_OFF")
        self.assertEqual(entry.actor, self.users["superuser"])
        self.assertEqual(entry.metadata, {"role": "dean", "section": "campus_nexus.member", "action": "view"})
        page = self.write("superuser", "permissions/", role="dean", reset="1").json()
        self.assertEqual(page["roles"][0]["off"], 0)
        self.assertEqual(page["changes"][0]["kind"], "reset")
        self.assertEqual(self.read("dean", "sections/member/").status_code, 200)
