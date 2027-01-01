"""Serves the built React staff app to signed-in staff."""
import json
from functools import lru_cache

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie

MANIFEST = "staff/manifest.json"


def _read_manifest():
    path = finders.find(MANIFEST)
    if path:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    with staticfiles_storage.open(MANIFEST) as handle:
        return json.loads(handle.read().decode("utf-8"))


@lru_cache(maxsize=1)
def _cached_assets():
    return _assets()


def _assets():
    entry = _read_manifest()["index.html"]
    base = f"{settings.STATIC_URL}staff/"
    return {
        "script": base + entry["file"],
        "styles": [base + name for name in entry.get("css", [])],
    }


@never_cache
@ensure_csrf_cookie
@staff_member_required
def staff_app(request, page=""):
    try:
        assets = _assets() if settings.DEBUG else _cached_assets()
    except (OSError, KeyError, ValueError):
        return render(request, "staff/not_built.html", status=503)
    return render(request, "staff/app.html", {"assets": assets})
