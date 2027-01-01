import hashlib
import re
import time
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponseRedirect, JsonResponse
from django.urls import reverse


class AssociationWhiteLabellingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Store the label on the request object — thread-safe, per-request scope.
        # Templates and admin can read request.association_label instead of mutating
        # the shared app_config.verbose_name, which caused race conditions under load.
        request.association_label = None
        if request.user.is_authenticated and not request.user.is_superuser:
            assoc_admin = getattr(request.user, "association_admin", None)
            if assoc_admin:
                request.association_label = assoc_admin.association.name
        response = self.get_response(request)
        return response


class AdminLoginRateLimitMiddleware:
    """
    Basic staff login rate limiter:
    - Tracks failed POSTs to /admin/login/ and the staff app's sign-in, counted together
    - Blocks repeated attempts from the same IP+username tuple for a lockout window
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def _is_enabled(self):
        return getattr(settings, "ENABLE_ADMIN_LOGIN_RATE_LIMIT", True)

    def _is_login_post(self, request):
        return request.method == "POST" and request.path in (reverse("admin:login"), reverse("staff:sign_in"))

    def _key_suffix(self, request):
        username = (request.POST.get("username") or "").strip().lower()
        xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
        remote_addr = (xff.split(",")[0] if xff else request.META.get("REMOTE_ADDR", "")).strip()
        raw = f"{remote_addr}:{username}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def __call__(self, request):
        if not self._is_enabled() or not self._is_login_post(request):
            return self.get_response(request)

        max_attempts = int(getattr(settings, "ADMIN_LOGIN_MAX_ATTEMPTS", 5))
        lockout_seconds = int(getattr(settings, "ADMIN_LOGIN_LOCKOUT_SECONDS", 60))
        if max_attempts <= 0:
            return self.get_response(request)

        now = int(time.time())
        username = (request.POST.get("username") or "").strip()
        suffix = self._key_suffix(request)
        attempts_key = f"admin_login_attempts:{suffix}"
        lock_key = f"admin_login_locked_until:{suffix}"

        in_staff_app = request.path == reverse("staff:sign_in")

        def _locked(locked_until):
            remaining = max(0, int(locked_until) - now)
            if in_staff_app:
                text = f"Too many tries. Wait {remaining} seconds, then try again."
                return JsonResponse({"errors": {"": [text]}, "wait": remaining}, status=429)
            login_path = reverse("admin:login")
            params = {
                "locked": "1",
                "lockout_until": str(int(locked_until)),
                "lockout_remaining": str(remaining),
                "username": username,
            }
            next_target = request.POST.get("next") or request.GET.get("next")
            if next_target:
                params["next"] = next_target
            return HttpResponseRedirect(f"{login_path}?{urlencode(params)}")

        locked_until = int(cache.get(lock_key) or 0)
        if locked_until > now:
            return _locked(locked_until)

        if locked_until:
            cache.delete(lock_key)
            cache.delete(attempts_key)

        response = self.get_response(request)

        login_success = bool(request.user.is_authenticated) and response.status_code in ((200,) if in_staff_app else (301, 302))
        if login_success:
            cache.delete(attempts_key)
            cache.delete(lock_key)
            return response

        attempts = int(cache.get(attempts_key) or 0) + 1
        cache.set(attempts_key, attempts, timeout=lockout_seconds)
        if attempts >= max_attempts:
            locked_until = now + lockout_seconds
            cache.set(lock_key, locked_until, timeout=lockout_seconds)
            return _locked(locked_until)

        return response


CLASSIC_RECORD = re.compile(r"campus_nexus/(?P<section>[a-z]+)/(?:(?P<record>\d+|add)/)?")


class ClassicAdminMiddleware:
    """
    Keep /admin/ for superusers. Everyone else, and anyone signed out, is taken to
    the same page of the staff app. /admin/login/ stays open to people who are
    signed out, as the way in if the staff app can't load.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        root = reverse("admin:index")
        page = request.path[len(root):]
        # Look at the address first: reading request.user loads the session, which most requests don't need.
        if (
            not request.path.startswith(root)
            or page in ("logout/", "password_reset/")
            or not getattr(settings, "CLASSIC_ADMIN_SUPERUSERS_ONLY", True)
            or request.user.is_superuser
        ):
            return self.get_response(request)
        if not request.user.is_authenticated:
            if page == "login/":
                return self.get_response(request)
            return HttpResponseRedirect(f"{reverse('staff:app')}?{urlencode({'next': request.get_full_path()})}")
        return HttpResponseRedirect(reverse("staff:app") + self._same_page(page))

    def _same_page(self, page):
        found = CLASSIC_RECORD.match(page)
        if not found:
            return ""
        record = found["record"] or ""
        return f"{found['section']}/{'new' if record == 'add' else record}"
