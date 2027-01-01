import gzip
import os
import shutil
import subprocess
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


def _option_value(value):
    """Quote a value for a MySQL option file."""
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


class Command(BaseCommand):
    help = "Back up the MySQL database, and optionally uploaded files, to a private folder."

    def add_arguments(self, parser):
        parser.add_argument("directory", help="Folder for backups. Keep it outside the website folder.")
        parser.add_argument("--media", action="store_true", help="Also back up uploaded files.")
        parser.add_argument("--keep", type=int, default=14, help="Database backups to keep.")
        parser.add_argument("--keep-media", type=int, default=2, help="Uploaded-file backups to keep.")

    def handle(self, *args, **options):
        if options["keep"] < 1 or options["keep_media"] < 1:
            raise CommandError("At least one backup must be kept.")

        directory = Path(options["directory"]).expanduser().resolve()
        media_root = Path(settings.MEDIA_ROOT).resolve()
        for served in (Path(settings.BASE_DIR).resolve(), media_root):
            if directory == served or served in directory.parents:
                raise CommandError("Backups hold member data, so keep them outside the website folder.")
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(0o700)

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self._write(directory / f"database-{stamp}.sql.gz", self._dump_database)
        self._prune(directory, "database-*.sql.gz", options["keep"])

        if options["media"] and media_root.is_dir():
            self._write(directory / f"media-{stamp}.tar.gz", lambda out: self._archive(media_root, out))
            self._prune(directory, "media-*.tar.gz", options["keep_media"])

    def _write(self, target, writer):
        """Write to a private temporary file, so a partial backup never looks complete."""
        handle, partial = tempfile.mkstemp(dir=target.parent, prefix=".partial-")
        try:
            with os.fdopen(handle, "wb") as out:
                writer(out)
            os.replace(partial, target)
        except BaseException:
            Path(partial).unlink(missing_ok=True)
            raise
        self.stdout.write(f"Backup saved: {target}")

    def _dump_database(self, out):
        db = settings.DATABASES["default"]
        if db["ENGINE"] != "django.db.backends.mysql":
            raise CommandError("backup_site supports MySQL and MariaDB only.")
        program = shutil.which("mysqldump") or shutil.which("mariadb-dump")
        if not program:
            raise CommandError("mysqldump was not found on this server.")

        # The password goes in a private file: command lines are visible to other processes.
        with tempfile.NamedTemporaryFile("w", suffix=".cnf") as config:
            config.write("[client]\n")
            for option, key in (("user", "USER"), ("password", "PASSWORD"), ("host", "HOST"), ("port", "PORT")):
                if db.get(key):
                    config.write(f"{option}={_option_value(db[key])}\n")
            config.flush()

            with tempfile.TemporaryFile() as errors:
                process = subprocess.Popen(
                    [
                        program,
                        f"--defaults-extra-file={config.name}",
                        "--single-transaction",
                        "--quick",
                        "--triggers",
                        "--no-tablespaces",
                        "--default-character-set=utf8mb4",
                        db["NAME"],
                    ],
                    stdout=subprocess.PIPE,
                    stderr=errors,
                )
                with process.stdout, gzip.GzipFile(fileobj=out, mode="wb") as compressed:
                    shutil.copyfileobj(process.stdout, compressed)
                if process.wait() != 0:
                    errors.seek(0)
                    raise CommandError("Database backup failed: " + errors.read().decode(errors="replace").strip())

    def _archive(self, media_root, out):
        with tarfile.open(fileobj=out, mode="w:gz") as archive:
            archive.add(media_root, arcname="media")

    def _prune(self, directory, pattern, keep):
        for old in sorted(directory.glob(pattern))[:-keep]:
            old.unlink()
