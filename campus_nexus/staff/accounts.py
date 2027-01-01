"""Signing in and out of the staff app, and everything about a person's own password."""
from django.conf import settings
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from campus_nexus.forms import StaffPasswordResetForm

from .sections import staff_api


def _refused(form):
    errors = {"" if name == "__all__" else name: [str(text) for text in texts] for name, texts in form.errors.items()}
    return JsonResponse({"errors": errors}, status=400)


@sensitive_post_parameters()
@never_cache
@require_POST
def sign_in(request):
    """Failed tries are counted, and then blocked, by AdminLoginRateLimitMiddleware."""
    form = AdminAuthenticationForm(request, data=request.POST)
    if not form.is_valid():
        return _refused(form)
    login(request, form.get_user())
    return JsonResponse({"id": request.user.pk})


@never_cache
@require_POST
def sign_out(request):
    logout(request)
    return JsonResponse({})


@sensitive_post_parameters()
@require_POST
@staff_api
def change_password(request):
    form = PasswordChangeForm(request.user, request.POST)
    if not form.is_valid():
        return _refused(form)
    form.save()
    update_session_auth_hash(request, form.user)
    return JsonResponse({})


@method_decorator([csrf_protect, never_cache], name="dispatch")
class PublicView(APIView):
    """Open to people who are signed out, so it is limited by address."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "staff_password"


class ForgotPasswordView(PublicView):
    def post(self, request):
        form = StaffPasswordResetForm(request.data)
        if not form.is_valid():
            return _refused(form)
        form.save(
            request=request, use_https=request.is_secure(),
            subject_template_name="registration/password_reset_subject.txt",
            email_template_name="registration/password_reset_email.html",
        )
        # The same answer whether or not the address has an account.
        return Response({})


class ResetPasswordView(PublicView):
    """Set a new password from an emailed link."""

    def _user(self, uid, token):
        users = get_user_model()
        try:
            user = users._default_manager.get(pk=force_str(urlsafe_base64_decode(uid)), is_active=True)
        except (TypeError, ValueError, OverflowError, users.DoesNotExist):
            return None
        return user if default_token_generator.check_token(user, token) else None

    def get(self, request, uid, token):
        user = self._user(uid, token)
        return Response({"username": user.get_username()} if user else {}, status=200 if user else 404)

    def post(self, request, uid, token):
        user = self._user(uid, token)
        if not user:
            return Response({"errors": {"": ["This link has expired or was already used. Ask for a new one."]}}, status=400)
        form = SetPasswordForm(user, request.data)
        if not form.is_valid():
            return _refused(form)
        form.save()
        # Older emails sent members here too. Their sign-in is in the member portal.
        return Response({"sign_in": "/staff/" if user.is_staff else settings.MEMBER_PORTAL_ORIGIN})
