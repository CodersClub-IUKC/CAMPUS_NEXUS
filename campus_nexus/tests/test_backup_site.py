import gzip
import stat
import tarfile
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings

COMMAND = "campus_nexus.management.commands.backup_site"
MYSQL = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": "campus",
        "USER": "user",
        "PASSWORD": 'pa"ss\\word#1',
        "HOST": "localhost",
        "PORT": "3306",
    }
}


class BackupSiteTests(SimpleTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.backups = self.root / "backups"
        self.media = self.root / "media"
        self.media.mkdir()
        (self.media / "photo.txt").write_text("photo")

    def backup(self, *args, script='cat "${1#--defaults-extra-file=}"; echo "ARGS $*"'):
        program = self.root / "mysqldump"
        program.write_text(f"#!/bin/sh\n{script}\n")
        program.chmod(0o755)
        with (
            mock.patch.object(settings, "DATABASES", MYSQL),
            mock.patch(f"{COMMAND}.shutil.which", return_value=str(program)),
            override_settings(MEDIA_ROOT=str(self.media)),
        ):
            call_command("backup_site", str(self.backups), *args, stdout=mock.Mock())

    def files(self, pattern):
        return sorted(self.backups.glob(pattern))

    def test_backup_is_private_and_password_stays_off_the_command_line(self):
        self.backup()

        (backup,) = self.files("*")
        content = gzip.decompress(backup.read_bytes()).decode()
        config, arguments = content.split("ARGS ")
        self.assertIn('password="pa\\"ss\\\\word#1"', config)
        self.assertNotIn("word#1", arguments)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.backups.stat().st_mode), 0o700)

    def test_failed_dump_leaves_no_file(self):
        with self.assertRaisesMessage(CommandError, "no access"):
            self.backup(script="echo partial; echo 'no access' >&2; exit 2")

        self.assertEqual(list(self.backups.iterdir()), [])

    def test_old_backups_are_pruned(self):
        self.backups.mkdir()
        for day in (1, 2, 3):
            (self.backups / f"database-2020010{day}-000000.sql.gz").touch()

        self.backup("--keep", "2")

        names = [path.name for path in self.files("database-*")]
        self.assertEqual(len(names), 2)
        self.assertEqual(names[0], "database-20200103-000000.sql.gz")

    def test_media_backup(self):
        self.backup("--media")

        (archive,) = self.files("media-*")
        with tarfile.open(archive) as tar:
            self.assertIn("media/photo.txt", tar.getnames())

    def test_refuses_a_folder_the_website_could_serve(self):
        for folder in (Path(settings.BASE_DIR) / "backups", Path(settings.MEDIA_ROOT)):
            with self.subTest(folder=folder), self.assertRaisesMessage(CommandError, "outside"):
                call_command("backup_site", str(folder))
