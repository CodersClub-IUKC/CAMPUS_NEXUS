import io
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from campus_nexus.models import Event, EventRegistration
from campus_nexus.services import event_posters

from .test_staff_sections import API, SectionTestCase


def picture(size=(40, 60), kind="JPEG", mode="RGB", color="red", **options):
    made = io.BytesIO()
    Image.new(mode, size, color).save(made, kind, **options)
    return SimpleUploadedFile(f"My poster.{kind.lower()}", made.getvalue())


class PreparePosterTests(SectionTestCase):
    def test_a_phone_photo_is_turned_shrunk_and_loses_its_hidden_details(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # taken with the phone on its side
        exif[0x010F] = "PhoneMaker"
        exif.get_ifd(0x8825)[1] = "N"
        made = event_posters.prepare_poster(picture((4000, 3000), exif=exif))
        self.assertRegex(made.name, r"^[0-9a-f]{32}\.jpg$")
        result = Image.open(made)
        self.assertEqual((result.format, result.size), ("JPEG", (1200, 1600)))
        self.assertFalse(result.getexif())

    def test_see_through_pictures_get_a_white_background(self):
        result = Image.open(event_posters.prepare_poster(picture(kind="PNG", mode="RGBA", color=(0, 0, 0, 0))))
        self.assertGreater(min(result.getpixel((5, 5))), 250)

    def test_oversized_and_damaged_pictures_are_refused(self):
        with mock.patch.object(event_posters, "MAX_UPLOAD_MB", 0), self.assertRaisesMessage(ValidationError, "larger than"):
            event_posters.prepare_poster(picture())
        with mock.patch.object(event_posters, "MAX_PIXELS", 10), self.assertRaisesMessage(ValidationError, "too many pixels"):
            event_posters.prepare_poster(picture())
        whole = picture((400, 400)).read()
        with self.assertRaisesMessage(ValidationError, "can't be read"):
            event_posters.prepare_poster(SimpleUploadedFile("a.jpg", whole[: len(whole) // 2]))


class EventPosterTests(SectionTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.media = Path(folder.name)
        settings = override_settings(MEDIA_ROOT=folder.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def files(self):
        return sorted(path.name for path in self.media.rglob("*") if path.is_file())

    def save(self, role, path="sections/event/new/", **extra):
        when = timezone.now() + timedelta(days=3)
        fields = {
            "title": "Moot court", "description": "Final", "venue": "Main Hall", "posted_by": self.our_charge.membership_id,
            "event_date_0": when.strftime("%Y-%m-%d"), "event_date_1": "11:00:00",
        }
        if role != "association_admin":
            fields["association"] = self.ours.pk
        with self.captureOnCommitCallbacks(execute=True):
            return self.write(role, path, **fields, **extra)

    def test_everyone_who_adds_events_can_add_a_poster_and_staff_see_it(self):
        for role in ("superuser", "guild", "association_admin"):
            response = self.save(role, poster=picture())
            self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(len(self.files()), 3)
        event = Event.objects.latest("pk")
        for role in ("dean", "guild", "association_admin"):
            shown = self.read(role, "dashboard/").json()["data"]["events"]
            self.assertIn(event.poster.url, [item["poster"] for item in shown])
        start = timezone.now()
        months = self.read("dean", "calendar/", **{"from": start.isoformat(), "to": (start + timedelta(days=9)).isoformat()})
        self.assertIn(event.poster.url, [item["poster"] for item in months.json()["events"]])
        self.assertEqual(self.read("dean", f"sections/event/{event.pk}/").json()["picture"], event.poster.url)
        row = self.read("guild", "sections/event/").json()["rows"][0]
        self.assertEqual(row["cells"][0], {"type": "image", "value": event.poster.url})

    def test_the_dean_and_other_associations_cannot_change_a_poster(self):
        event = Event.objects.create(
            association=self.theirs, title="Theirs", description="x", venue="x", event_date=timezone.now() + timedelta(days=2)
        )
        self.assertEqual(self.save("dean", poster=picture()).status_code, 403)
        for role in ("dean", "association_admin"):
            self.assertEqual(self.save(role, f"sections/event/{event.pk}/", poster=picture()).status_code, 403)
        self.assertEqual(self.files(), [])

    def test_a_file_that_is_not_a_picture_is_explained(self):
        response = self.save("guild", poster=SimpleUploadedFile("poster.jpg", b"<script>alert(1)</script>"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("poster", response.json()["errors"])
        self.assertFalse(Event.objects.exists())

    def test_replaced_removed_and_deleted_posters_leave_no_files_behind(self):
        path = f"sections/event/{self.save('guild', poster=picture()).json()['id']}/"
        first = self.files()
        self.assertEqual(self.save("guild", path).status_code, 200)
        self.assertEqual(self.files(), first)  # saving without touching the poster keeps it
        self.assertEqual(self.save("guild", path, poster=picture(color="blue")).status_code, 200)
        second = self.files()
        self.assertEqual(len(second), 1)
        self.assertNotEqual(second, first)
        self.assertEqual(self.save("guild", path, **{"poster-clear": "on"}).status_code, 200)
        self.assertFalse(Event.objects.get().poster)
        self.assertEqual(self.files(), [])
        self.save("guild", path, poster=picture())
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.sign_in("guild").post(f"{API}{path}delete/", {"post": "yes"}).status_code, 200)
        self.assertEqual(self.files(), [])

    def test_members_get_the_poster_address_or_nothing(self):
        event = Event.objects.get(pk=self.save("guild", poster=picture()).json()["id"])
        plain = Event.objects.get(pk=self.save("guild").json()["id"])
        member = self.our_charge.membership.member
        member.user = self.users["student"]
        member.save()
        EventRegistration.objects.create(event=event, member=member)
        client = APIClient()
        client.force_authenticate(self.users["student"])
        shown = {item["id"]: item["poster"] for item in client.get("/api/v1/events/").json()["results"]}
        full = f"http://testserver{event.poster.url}"
        self.assertEqual(shown, {event.pk: full, plain.pk: None})
        self.assertEqual(client.get(f"/api/v1/events/{event.pk}/").json()["poster"], full)
        self.assertEqual(client.get("/api/v1/event-registrations/").json()["results"][0]["event"]["poster"], full)
