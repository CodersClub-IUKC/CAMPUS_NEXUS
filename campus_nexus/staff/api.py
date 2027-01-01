"""
JSON for the staff app.

Staff sign in through Django admin, so these views use the admin session and CSRF
protection. Every write goes through the matching ModelAdmin, which keeps role
rules, validation, emails and audit entries in one place.
"""
from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from campus_nexus.models import Announcement, Association, Charge, Event, Expense, Faculty, Membership, Payment

from . import dashboards
from .workspace import (
    ROLE_LABELS,
    available_models,
    build_navigation,
    get_association,
    get_role,
    get_theme,
    search_everything,
    section_url,
)


class StaffSessionAuthentication(SessionAuthentication):
    """Answer 401, not 403, when nobody is signed in, so the app can ask for a sign-in."""

    def authenticate_header(self, request):
        return "Session"


class IsStaffMember(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_active and request.user.is_staff)


class StaffView(APIView):
    authentication_classes = [StaffSessionAuthentication]
    permission_classes = [IsStaffMember]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response


def _can_add(request, model):
    return bool(admin.site._registry[model].has_add_permission(request))


def _form_errors(form):
    return {name: [str(message) for message in messages] for name, messages in form.errors.items()}


class SessionView(StaffView):
    def get(self, request):
        user = request.user
        role = get_role(user)
        association = get_association(user)
        return Response(
            {
                "user": {
                    "name": user.get_full_name() or user.get_username(),
                    "first_name": user.first_name or user.get_username(),
                },
                "role": role,
                "role_label": ROLE_LABELS.get(role, "Staff"),
                "association": association
                and {
                    "name": association.name,
                    "logo": association.logo_image.url if association.logo_image else None,
                },
                "theme": get_theme(user),
                "navigation": build_navigation(request),
                "links": {key: url for key, (_name, url) in available_models(request).items()},
                "can_add": {
                    model.__name__: _can_add(request, model)
                    for model in (Announcement, Event, Expense, Membership, Payment)
                },
                "classic_admin": reverse("admin:index"),
                "password_change": reverse("admin:password_change"),
                "logout": reverse("admin:logout"),
            }
        )


class DashboardView(StaffView):
    def get(self, request):
        role = get_role(request.user)
        build = dashboards.BY_ROLE.get(role)
        return Response({"role": role, "data": build(request) if build else None})


class SearchView(StaffView):
    def get(self, request):
        query = (request.query_params.get("q") or "").strip()[:100]
        return Response({"query": query, "groups": search_everything(request, query) if len(query) >= 2 else []})


def _open_charges(request):
    """Charges this person may record a payment against."""
    payment_admin = admin.site._registry[Payment]
    if not payment_admin.has_add_permission(request):
        raise PermissionDenied
    charges = Charge.objects.exclude(status="cancelled")
    if not request.user.is_superuser:
        charges = charges.filter(association=request.user.association_admin.association)
    return charges


class OpenChargesView(StaffView):
    def get(self, request):
        charges = _open_charges(request)
        for word in (request.query_params.get("q") or "").split()[:5]:
            charges = charges.filter(
                Q(membership__member__first_name__icontains=word)
                | Q(membership__member__last_name__icontains=word)
                | Q(membership__member__registration_number__icontains=word)
                | Q(title__icontains=word)
            )
        return Response({"results": dashboards.open_charges(charges, limit=20)})


class RecordPaymentView(StaffView):
    """Record cash received against one open charge."""

    @transaction.atomic
    def post(self, request):
        try:
            # Locked so two people can't both collect the same balance.
            charge = _open_charges(request).select_for_update().get(pk=int(request.data.get("charge")))
        except (Charge.DoesNotExist, TypeError, ValueError):
            return Response({"errors": {"charge": ["Choose a charge that is still open."]}}, status=400)

        payment_admin = admin.site._registry[Payment]
        now = timezone.localtime()
        # PaymentAdminForm asks for a fee, or for the details of a one-off charge.
        form = payment_admin.get_form(request)(
            data={
                "membership": charge.membership_id,
                "fee": charge.fee_id or "",
                "purpose": charge.purpose,
                "title": charge.title or charge.get_purpose_display(),
                "amount_due": charge.amount_due,
                "amount_paid": request.data.get("amount"),
                "paid_at_0": now.strftime("%Y-%m-%d"),
                "paid_at_1": now.strftime("%H:%M:%S"),
                "payment_method": "cash",
                "status": "recorded",
            },
            instance=Payment(charge=charge),
        )
        if not form.is_valid():
            return Response({"errors": _form_errors(form)}, status=400)
        try:
            payment = form.save(commit=False)
            payment_admin.save_model(request, payment, form, change=False)
        except ValidationError as error:
            transaction.set_rollback(True)
            return Response({"errors": getattr(error, "message_dict", {"amount_paid": error.messages})}, status=400)
        payment_admin.log_addition(request, payment, [{"added": {}}])
        charge.refresh_from_db()
        return Response(
            {
                "reference": payment.reference_code,
                "member": charge.membership.member.full_name,
                "amount": float(payment.amount_paid),
                "balance": float(charge.balance),
            },
            status=201,
        )


class DraftAnnouncementView(StaffView):
    """Start an announcement as a draft. Publishing stays on the announcement's own page."""

    def get(self, request):
        """The faculties and associations a draft can be addressed to."""
        if not _can_add(request, Announcement):
            raise PermissionDenied
        return Response(
            {
                "faculties": list(Faculty.objects.order_by("name").values("id", "name")),
                "associations": list(Association.objects.order_by("name").values("id", "name")),
            }
        )

    @transaction.atomic
    def post(self, request):
        if not _can_add(request, Announcement):
            raise PermissionDenied
        announcement_admin = admin.site._registry[Announcement]
        data = {name: request.data.get(name) or "" for name in ("title", "message", "audience", "association", "faculty")}
        form = announcement_admin.get_form(request)(data=data)
        if not form.is_valid():
            return Response({"errors": _form_errors(form)}, status=400)
        announcement = form.save(commit=False)
        announcement.is_published = False
        announcement_admin.save_model(request, announcement, form, change=False)
        form.save_m2m()
        announcement_admin.log_addition(request, announcement, [{"added": {}}])
        return Response(
            {
                "id": announcement.pk,
                "title": announcement.title,
                "url": f"{section_url(Announcement)}{announcement.pk}",
            },
            status=201,
        )
