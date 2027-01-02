from datetime import timedelta
from django.db import models
from django.contrib import admin, messages
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponseForbidden, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.template.response import TemplateResponse
from django.urls import path, resolve, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.http import require_http_methods

from campus_nexus.models import (
    Announcement, Association, AssociationAdmin, AssociationPaymentInstruction, AuditLog,
    Bill, BillableItem, BillMembership,
    Cabinet, CabinetMember, Charge, Course,
    Dean, Event, Expense, Faculty, Fee, Feedback,
    Guild, GuildCabinet, GuildExecutive,
    Member, MemberNotificationPreference, Membership, MembershipApplication, Notification, Payment,
    EventRegistration,
)
from campus_nexus.services.charges import get_or_create_charge_for_fee, create_charge_custom
from .notifications.email_utils import send_payment_recorded_email
from campus_nexus.services.subscriptions import ensure_current_subscription_charge, get_subscription_fee, recompute_overdue_flags_for_association
from campus_nexus.services.subscription_emails import send_subscription_reminder_email
from campus_nexus.services.audit import record_audit_event
from campus_nexus.services.event_posters import prepare_poster
from campus_nexus.services.onboarding import send_onboarding_invitation_email
from campus_nexus.services.membership_application import (
    MembershipApplicationError,
    approve_membership_application,
    get_required_membership_fee,
    reject_membership_application,
)
from campus_nexus.services.member_portal_account import (
    MemberPortalAccountError,
    activate_member_portal_account,
    disable_member_portal_account,
    enable_member_portal_account,
    send_member_portal_setup_email,
)
from campus_nexus.services.membership_cards import (
    membership_card_available,
    membership_verification_path,
    rotate_membership_verification_token,
)

# ---------------------------------------------------------------------
# Mixins
# ---------------------------------------------------------------------
class SuperuserOnlyMixin:
    """Restricts an admin class to superusers only."""
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


class CheckUserIdentityMixin:
    def is_superuser(self, request):
        return request.user.is_superuser

    def get_association_admin(self, request):
        return getattr(request.user, "association_admin", None)

    def is_association_admin(self, request):
        return self.get_association_admin(request) is not None

    def get_guild_admin(self, request):
        return getattr(request.user, "guild", None)

    def is_guild_admin(self, request):
        return self.get_guild_admin(request) is not None

    def get_dean(self, request):
        return getattr(request.user, "dean", None)

    def is_dean(self, request):
        return self.get_dean(request) is not None



# ---------------------------------------------------------------------
# Inlines (MUST be defined before they are referenced)
# ---------------------------------------------------------------------
from django.core.exceptions import PermissionDenied

class AssociationInlineGuardMixin(CheckUserIdentityMixin):
    """
    Inline access rules when shown under AssociationModelAdmin:
    - Guild/superuser: full
    - Dean: view-only
    - Association admin: edit only when viewing own association, otherwise view-only
    """

    def _is_own_association_page(self, request, obj):
        assoc_admin = getattr(request.user, "association_admin", None)
        if not assoc_admin or not obj:
            return False
        return obj.id == assoc_admin.association_id

    def has_add_permission(self, request, obj=None):
        if request.user.is_superuser or self.is_guild_admin(request):
            return True
        if self.is_dean(request):
            return False
        if self.is_association_admin(request):
            return self._is_own_association_page(request, obj)
        return False

    def has_change_permission(self, request, obj=None):
        if request.user.is_superuser or self.is_guild_admin(request):
            return True
        if self.is_dean(request):
            return False
        if self.is_association_admin(request):
            return self._is_own_association_page(request, obj)
        return False

    def has_delete_permission(self, request, obj=None):
        if request.user.is_superuser or self.is_guild_admin(request):
            return True
        if self.is_dean(request):
            return False
        if self.is_association_admin(request):
            return self._is_own_association_page(request, obj)
        return False

    def get_readonly_fields(self, request, obj=None):
        ro = list(super().get_readonly_fields(request, obj) or ())
        if self.is_dean(request):
            # everything readonly
            return [f.name for f in self.model._meta.fields]
        if self.is_association_admin(request) and not self._is_own_association_page(request, obj):
            return [f.name for f in self.model._meta.fields]
        return ro

class CabinetMemberInline(CheckUserIdentityMixin, admin.TabularInline):
    model = CabinetMember
    extra = 0
    show_change_link = False
    autocomplete_fields = ("member",)

    # Ensures dropdown/autocomplete only shows members who belong to the cabinet's association
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "member" and getattr(request.user, "association_admin", None) and not self.is_guild_admin(request):
            assoc = request.user.association_admin.association
            kwargs["queryset"] = Member.objects.filter(memberships__association=assoc).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

class MembershipInline(AssociationInlineGuardMixin, admin.TabularInline):
    model = Membership
    extra = 0
    autocomplete_fields = ("member",)
    show_change_link = False
    fields = ("member", "status", "joined_at")
    readonly_fields = ("joined_at",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin and self.parent_object and self.parent_object.id != assoc_admin.association_id:
            return qs.none()
        return qs

    def get_formset(self, request, obj=None, **kwargs):
        # store parent object for get_queryset
        self.parent_object = obj
        return super().get_formset(request, obj, **kwargs)

class FeeInline(AssociationInlineGuardMixin, admin.TabularInline):
    model = Fee
    extra = 0
    show_change_link = False
    fields = ("fee_type", "amount", "duration_months", "created_at")
    readonly_fields = ("created_at",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin and self.parent_object and self.parent_object.id != assoc_admin.association_id:
            return qs.none()
        return qs

    def get_formset(self, request, obj=None, **kwargs):
        self.parent_object = obj
        return super().get_formset(request, obj, **kwargs)

class CabinetInline(AssociationInlineGuardMixin, admin.TabularInline):
    model = Cabinet
    extra = 0
    show_change_link = False 
    fields = ("year",)

class GuildExecutiveInline(admin.TabularInline):
    model = GuildExecutive
    extra = 0
    show_change_link = True
    autocomplete_fields = ("member", "reports_to")
    fields = ("group_label", "position_type", "ministry", "member", "reports_to", "photo", "photo_preview")
    readonly_fields = ("group_label", "photo_preview")

    def group_label(self, obj):
        t = getattr(obj, "position_type", "")
        if t in ["guild_president", "lady_vice", "vice_lady_vice", "prime_minister"]:
            return "TOP EXECUTIVE"
        if t == "minister":
            return "MINISTERS"
        if t == "state_minister":
            return "STATE MINISTERS"
        return ""
    group_label.short_description = ""

    def photo_preview(self, obj):
        if obj and obj.photo:
            return format_html(
                '<img src="{}" style="width:34px;height:34px;border-radius:50%;object-fit:cover;" />',
                obj.photo.url
            )
        if obj and obj.member and obj.member.photo:
            return format_html(
                '<img src="{}" style="width:34px;height:34px;border-radius:50%;object-fit:cover;" />',
                obj.member.photo.url
            )
        return "—"
    photo_preview.short_description = ""

class AssociationPresidentInline(admin.StackedInline):
    model = AssociationAdmin
    can_delete = False
    extra = 0
    fields = ("user", "title", "bio", "profile_photo", "photo_preview")
    readonly_fields = ("user", "photo_preview")

    def photo_preview(self, obj):
        if obj and obj.profile_photo:
            return format_html(
                '<img src="{}" style="width:80px;height:80px;border-radius:50%;object-fit:cover;" />',
                obj.profile_photo.url
            )
        return "—"
    photo_preview.short_description = "Preview"

# ---------------------------------------------------------------------
# Role assignment models (superuser only)
# ---------------------------------------------------------------------
@admin.register(Guild)
class GuildAdmin(SuperuserOnlyMixin, admin.ModelAdmin):
    list_display = ("user",)
    search_fields = ("user__username", "user__email")
    ordering = ("user__username",)
    raw_id_fields = ("user",)


@admin.register(Dean)
class DeanAdmin(SuperuserOnlyMixin, admin.ModelAdmin):
    """Dean of Students role assignment. Creating a record here grants the Dean role."""
    list_display = ("user",)
    search_fields = ("user__username", "user__email")
    raw_id_fields = ("user",)


@admin.register(AssociationAdmin)
class AssociationAdminAdmin(SuperuserOnlyMixin, admin.ModelAdmin):
    list_display = ("association", "user", "title")
    search_fields = (
        "association__name",
        "user__username",
        "user__first_name",
        "user__last_name",
    )
    fields = ("association", "user", "title", "bio", "profile_photo")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change:
            return

        inviter = request.user.get_full_name() or request.user.get_username()
        try:
            sent = send_onboarding_invitation_email(
                user=obj.user,
                invited_by=inviter,
            )
        except Exception as exc:
            messages.warning(
                request,
                f"Association admin was created, but invitation email failed: {exc}",
            )
            return

        if sent:
            messages.success(request, f"Invitation email sent to {obj.user.email}.")
            return

        messages.warning(
            request,
            "Association admin was created, but no invitation email was sent because the user has no email.",
        )

# ---------------------------------------------------------------------
# Core models
# ---------------------------------------------------------------------
@admin.register(Faculty)
class FacultyAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)

    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_change_permission(self, request, obj=None):
        if request.user.is_superuser or self.is_guild_admin(request):
            return True
        if self.is_association_admin(request):
            return True
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or self.is_guild_admin(request)

@admin.register(Course)
class CourseAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("name", "faculty")
    list_filter = ("faculty",)
    search_fields = ("name", "faculty__name")

    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or self.is_guild_admin(request)


@admin.register(Association)
class AssociationModelAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    """
    Association details page:
    - Guild: full edit
    - Dean: view-only
    - Association admin: can edit only branding fields
    """
    list_display = ("name", "faculty","president_name", "created_at", "description")
    search_fields = ("name",)
    list_filter = ("faculty",)
    ordering = ("-created_at",)

    # Association "details screen" additions
    inlines = [AssociationPresidentInline, MembershipInline, FeeInline, CabinetInline]

    BRANDING_FIELDS = ("description", "logo_image")
    
    fieldsets = (
    ("Overview", {
        "fields": ("name", "faculty", "total_members"),
    }),
    ("Branding", {
        "fields": BRANDING_FIELDS,
    }),
    ("System", {
        "fields": ("created_at",),
    }),
)
    
    change_form_template = "admin/campus_nexus/association/change_form.html"

    def _is_own_association_page(self, request, obj):
        assoc_admin = getattr(request.user, "association_admin", None)
        if not assoc_admin or not obj:
            return False
        return obj.id == assoc_admin.association_id
    
    def president_name(self, obj):
        # Prefer the latest cabinet member whose role is president.
        for cabinet in sorted(obj.cabinets.all(), key=lambda c: c.id, reverse=True):
            for cabinet_member in cabinet.cabinet_members.all():
                role_value = (cabinet_member.role or "").strip().lower()
                if "president" in role_value and "vice" not in role_value:
                    return cabinet_member.member.full_name

        # Fallback to assigned AssociationAdmin user.
        admin_obj = obj.admins.select_related("user").order_by("id").first()
        if admin_obj and admin_obj.user:
            return admin_obj.user.get_full_name() or admin_obj.user.username
        return "—"
    president_name.short_description = "President"


    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_association_admin(request)
            or self.is_dean(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_change_permission(self, request, obj=None):
        if request.user.is_superuser or self.is_guild_admin(request):
            return True

        # Association admin can "enter change page" for any association,
    
        if self.is_association_admin(request):
            return True

        return False  # dean is view-only
    
    def total_members(self, obj):
        return obj.memberships.count()

    total_members.short_description = "Total Members"
    
    def total_events_posted(self, obj):
        return obj.events.count()
    total_events_posted.short_description = "Total Events Posted"
    
    def total_fees_collected(self, obj):
        """
        Assumes you have Payment model with `amount`
        and it links to Association either directly or via membership.
        Update the queryset path if your Payment relationships differ.
        """
        
        if hasattr(Payment, "association"):
            total = Payment.objects.filter(association=obj).aggregate(s=Sum("amount_paid"))["s"]
        else:
            total = Payment.objects.filter(membership__association=obj, status="recorded").aggregate(s=Sum("amount_paid"))["s"]

        return total or 0
    total_fees_collected.short_description = "Total Fees Collected"

    def get_queryset(self, request):
        qs = super().get_queryset(request).prefetch_related(
            "admins__user",
            "cabinets__cabinet_members__member",
        )

        # Everyone with access can view all associations (including association admins)
        if (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        ):
            return qs

        return qs.none()

    def get_readonly_fields(self, request, obj=None):
        # all DB fields except `id`
        fields = [f.name for f in self.model._meta.fields if f.name != "id"]

        # Always read-only computed stats
        stat_fields = ("total_members", "total_events_posted", "total_fees_collected")
        fields.extend(stat_fields)

        # Dean: fully read-only
        if self.is_dean(request) and not request.user.is_superuser:
            return fields

        # Guild/Superuser: can edit association, but stats remain readonly
        if request.user.is_superuser or self.is_guild_admin(request):
            return ("theme_css_file", "created_at") + stat_fields

        # Association admin: branding-only for OWN association, otherwise fully read-only
        if self.is_association_admin(request):
            assoc = request.user.association_admin.association

            # Viewing another association -> everything read-only
            if obj and obj.id != assoc.id:
                return fields

            # Own association -> only branding fields editable; stats always readonly
            readonly = set(fields) - set(self.BRANDING_FIELDS)
            return tuple(sorted(readonly))

        return fields

    def get_fieldsets(self, request, obj=None):
        # Association admin viewing another association: hide sensitive/system sections.
        if self.is_association_admin(request) and obj and not self._is_own_association_page(request, obj):
            return (
                ("Overview", {"fields": ("name", "faculty")}),
                ("Branding", {"fields": self.BRANDING_FIELDS}),
            )
        return self.fieldsets

    def get_inlines(self, request, obj=None):
        # Association admin viewing another association: hide Memberships and Fees tabs.
        if self.is_association_admin(request) and obj and not self._is_own_association_page(request, obj):
            return [AssociationPresidentInline, CabinetInline]
        return self.inlines

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        obj = self.get_object(request, object_id)
        is_other_assoc_for_assoc_admin = (
            self.is_association_admin(request) and obj and not self._is_own_association_page(request, obj)
        )

        members_count = Membership.objects.filter(association=obj).values("member_id").distinct().count()
        events_count = Event.objects.filter(association=obj).count()
        total_collected = (
            Payment.objects.filter(membership__association=obj, status="recorded").aggregate(total=Sum("amount_paid"))["total"] or 0
        )

        stats_cards = []

        if is_other_assoc_for_assoc_admin:
            extra_context["stats_cards"] = stats_cards
            return super().change_view(request, object_id, form_url, extra_context=extra_context)

        # always allowed cards (for everyone who can view this association)
        stats_cards.append({"label": "Total Members", "value": members_count})
        stats_cards.append({"label": "Total Events Posted", "value": events_count})

        # only dean/guild/superuser OR association admin on own association can see collections
        show_collections = False
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            show_collections = True
        elif self.is_association_admin(request):
            own_assoc = request.user.association_admin.association
            show_collections = (own_assoc.id == obj.id)

        if show_collections:
            stats_cards.append({"label": "Total Fees Collected", "value": total_collected})

        extra_context["stats_cards"] = stats_cards
        return super().change_view(request, object_id, form_url, extra_context=extra_context)

    
    def save_model(self, request, obj, form, change):
        if self.is_association_admin(request) and not (request.user.is_superuser or self.is_guild_admin(request)):
            own_assoc = request.user.association_admin.association
            if obj.id != own_assoc.id:
                raise PermissionDenied("You can only edit your own association.")
        super().save_model(request, obj, form, change)


@admin.register(AssociationPaymentInstruction)
class AssociationPaymentInstructionAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = (
        "association",
        "payment_method",
        "payment_location",
        "pay_to",
        "contact_phone",
        "is_active",
        "updated_at",
    )
    list_filter = ("payment_method", "is_active", "association")
    search_fields = ("association__name", "payment_location", "pay_to", "contact_phone")
    list_select_related = ("association",)
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        ("Payment Instruction", {
            "fields": (
                "association",
                "payment_method",
                "payment_location",
                "pay_to",
                "contact_phone",
                "instructions",
                "is_active",
            )
        }),
        ("Audit", {"fields": ("created_at", "updated_at")}),
    )

    def has_module_permission(self, request):
        return request.user.is_superuser or bool(self.is_association_admin(request))

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        if self.is_dean(request) or self.is_guild_admin(request):
            return False
        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False
        if obj is not None:
            return obj.association_id == assoc_admin.association_id
        return True

    def has_add_permission(self, request):
        if self.is_dean(request) or self.is_guild_admin(request):
            return False
        return request.user.is_superuser or bool(self.get_association_admin(request))

    def has_change_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        if self.is_dean(request) or self.is_guild_admin(request):
            return False
        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False
        if obj is not None:
            return obj.association_id == assoc_admin.association_id
        return True

    def has_delete_permission(self, request, obj=None):
        return self.has_change_permission(request, obj)

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("association")
        if request.user.is_superuser:
            return qs
        assoc_admin = self.get_association_admin(request)
        if assoc_admin and not (self.is_dean(request) or self.is_guild_admin(request)):
            return qs.filter(association_id=assoc_admin.association_id)
        return qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "association" and self.is_association_admin(request) and not request.user.is_superuser:
            kwargs["queryset"] = Association.objects.filter(pk=request.user.association_admin.association_id)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if self.is_association_admin(request) and not request.user.is_superuser:
            obj.association = request.user.association_admin.association
        obj.full_clean()
        super().save_model(request, obj, form, change)


@admin.register(Notification)
class NotificationAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("recipient", "title", "notification_type", "is_read", "created_at")
    list_filter = ("notification_type", "is_read", "created_at")
    search_fields = (
        "recipient__username",
        "recipient__email",
        "recipient__member_profile__first_name",
        "recipient__member_profile__last_name",
        "recipient__member_profile__registration_number",
        "title",
    )
    readonly_fields = (
        "recipient",
        "title",
        "message",
        "notification_type",
        "is_read",
        "created_at",
        "read_at",
        "related_url",
        "related_object_type",
        "related_object_id",
        "deduplication_key",
    )
    fieldsets = (
        ("Notification", {"fields": ("recipient", "title", "message", "notification_type", "is_read")}),
        ("Navigation", {"fields": ("related_url", "related_object_type", "related_object_id")}),
        ("System", {"fields": ("created_at", "read_at", "deduplication_key")}),
    )

    def has_module_permission(self, request):
        return request.user.is_superuser or self.is_dean(request)

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser or self.is_dean(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("recipient", "recipient__member_profile")
        if request.user.is_superuser or self.is_dean(request):
            return qs
        return qs.none()


@admin.register(MemberNotificationPreference)
class MemberNotificationPreferenceAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("member", "event_notifications", "announcement_notifications", "updated_at")
    list_filter = ("event_notifications", "announcement_notifications", "updated_at")
    search_fields = (
        "member__first_name",
        "member__last_name",
        "member__email",
        "member__registration_number",
    )
    readonly_fields = ("member", "event_notifications", "announcement_notifications", "created_at", "updated_at")
    list_select_related = ("member",)

    def has_module_permission(self, request):
        return request.user.is_superuser or self.is_dean(request)

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser or self.is_dean(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("member")
        if request.user.is_superuser or self.is_dean(request):
            return qs
        return qs.none()


@admin.register(Member)
class MemberAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    search_fields = ("registration_number", "email", "phone", "first_name", "last_name", "national_id_number")
    list_display = ("photo_thumb", "first_name", "last_name", "registration_number", "email", "phone", "member_type")
    readonly_fields = (
        "photo_preview",
        "portal_account_status",
        "portal_account_message",
        "portal_account_actions",
        "linked_user_display",
        "portal_username",
        "portal_user_email",
        "portal_user_active_status",
        "portal_last_login",
        "portal_date_joined",
        "created_at",
        "created_by",
        "created_in_association",
    )
    ordering = ("first_name", "last_name")
    list_filter = ("member_type", "faculty", "course")
    fieldsets = (
        ("Profile Photo", {"fields": ("photo_preview", "photo")}),
        ("Personal Details", {"fields": ("first_name", "last_name", "email", "phone", "nationality", "member_type")}),
        ("Academic Details", {"fields": ("registration_number", "national_id_number", "faculty", "course")}),
        (
            "Portal Account",
            {
                "fields": (
                    "portal_account_status",
                    "portal_account_message",
                    "portal_account_actions",
                    "linked_user_display",
                    "portal_username",
                    "portal_user_email",
                    "portal_user_active_status",
                    "portal_last_login",
                    "portal_date_joined",
                )
            },
        ),
        ("Audit", {"fields": ("created_at", "created_by", "created_in_association")}),
    )

    def has_module_permission(self, request):
        if request.user.is_superuser:
            return True
        return hasattr(request.user, "guild") or hasattr(request.user, "dean")

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser or hasattr(request.user, "guild") or hasattr(request.user, "dean"):
            return True
        
        try:
            match = resolve(request.path_info)
            if match.url_name == "autocomplete":
                app_label = request.GET.get("app_label")
                model_name = request.GET.get("model_name")
                field_name = request.GET.get("field_name")
                if (
                    app_label == "campus_nexus"
                    and field_name == "member"
                    and model_name in {"membership", "cabinetmember"}
                ):
                    return True
        except Exception:
            pass
        
        return False

    def has_add_permission(self, request):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or self.is_guild_admin(request)

    def get_readonly_fields(self, request, obj=None):
        base_readonly = list(self.readonly_fields)
        if request.user.is_superuser or self.is_guild_admin(request):
            return base_readonly
        return [f.name for f in self.model._meta.fields] + base_readonly

    def change_view(self, request, object_id, form_url="", extra_context=None):
        self._portal_request = request
        return super().change_view(request, object_id, form_url=form_url, extra_context=extra_context)

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "<path:object_id>/portal-account/activate/",
                self.admin_site.admin_view(self.activate_portal_account_view),
                name="campus_nexus_member_activate_portal_account",
            ),
            path(
                "<path:object_id>/portal-account/send-setup-link/",
                self.admin_site.admin_view(self.send_portal_setup_link_view),
                name="campus_nexus_member_send_portal_setup_link",
            ),
            path(
                "<path:object_id>/portal-account/disable/",
                self.admin_site.admin_view(self.disable_portal_account_view),
                name="campus_nexus_member_disable_portal_account",
            ),
            path(
                "<path:object_id>/portal-account/enable/",
                self.admin_site.admin_view(self.enable_portal_account_view),
                name="campus_nexus_member_enable_portal_account",
            ),
        ]
        return custom + urls

    def _can_manage_portal_account(self, request):
        return request.user.is_superuser or self.is_guild_admin(request)

    def _portal_action_redirect(self, request, object_id):
        return HttpResponseRedirect(
            f"{reverse('admin:campus_nexus_member_change', args=[object_id])}#portal-account-tab"
        )

    def _get_member_for_portal_action(self, request, object_id):
        member = self.get_object(request, object_id)
        if member is None:
            raise PermissionDenied("Member not found.")
        if not self._can_manage_portal_account(request):
            raise PermissionDenied("You are not allowed to manage member portal accounts.")
        return member

    def _run_portal_action(self, request, object_id, callback, success_message):
        if request.method != "POST":
            messages.error(request, "Portal account actions must be submitted from the Member admin page.")
            return self._portal_action_redirect(request, object_id)
        try:
            member = self._get_member_for_portal_action(request, object_id)
            callback(member)
            if success_message:
                messages.success(request, success_message)
        except MemberPortalAccountError as exc:
            messages.error(request, exc.message)
        return self._portal_action_redirect(request, object_id)

    def activate_portal_account_view(self, request, object_id):
        def action(member):
            result = activate_member_portal_account(member=member, activated_by=request.user)
            member.refresh_from_db()
            if result.email_sent:
                messages.success(
                    request,
                    (
                        f"Portal account activated for {member.full_name}. "
                        f"Username: {result.user.username}. A password setup link has been sent."
                    ),
                )
            else:
                detail = f" {result.email_error}" if result.email_error else ""
                messages.warning(
                    request,
                    (
                        f"Portal account activated for {member.full_name}. "
                        f"Username: {result.user.username}. "
                        "The password setup email could not be sent. "
                        "Use 'Send Password Setup Link' to retry."
                        f"{detail}"
                    ),
                )

        return self._run_portal_action(
            request,
            object_id,
            action,
            "",
        )

    def send_portal_setup_link_view(self, request, object_id):
        return self._run_portal_action(
            request,
            object_id,
            lambda member: send_member_portal_setup_email(member=member, sent_by=request.user),
            "Password setup link sent.",
        )

    def disable_portal_account_view(self, request, object_id):
        return self._run_portal_action(
            request,
            object_id,
            lambda member: disable_member_portal_account(member=member, disabled_by=request.user),
            "Portal access disabled.",
        )

    def enable_portal_account_view(self, request, object_id):
        return self._run_portal_action(
            request,
            object_id,
            lambda member: enable_member_portal_account(member=member, enabled_by=request.user),
            "Portal access enabled.",
        )

    def photo_thumb(self, obj):
        if obj and obj.photo:
            return format_html(
                '<img src="{}" style="width:28px;height:28px;border-radius:50%;object-fit:cover;" />',
                obj.photo.url,
            )
        return "—"
    photo_thumb.short_description = ""

    def photo_preview(self, obj):
        if obj and obj.photo:
            return format_html(
                '<img src="{}" style="width:110px;height:110px;border-radius:50%;object-fit:cover;border:2px solid #d5dce5;" />',
                obj.photo.url,
            )
        return "No photo uploaded."
    photo_preview.short_description = "Current photo"

    def portal_account_status(self, obj):
        if not obj or not obj.user_id:
            return "Not Activated"
        return "Active" if obj.user.is_active else "Inactive"
    portal_account_status.short_description = "Portal Account Status"

    def portal_account_message(self, obj):
        if not obj or not obj.user_id:
            return "This member does not yet have access to the Campus Nexus Member Portal."
        if obj.user.is_active:
            return "This member has an active Campus Nexus Member Portal account."
        return "This member has a linked portal account, but portal access is currently disabled."
    portal_account_message.short_description = "Portal Account Notes"

    def _portal_button(self, request, url_name, obj, label, css_class="btn-primary"):
        url = reverse(f"admin:{url_name}", args=[obj.pk])
        return format_html(
            '<button type="submit" formaction="{}" formmethod="post" '
            'class="btn {} btn-sm" style="margin:0 6px 6px 0;">{}</button>',
            url,
            css_class,
            label,
        )

    def portal_account_actions(self, obj):
        request = getattr(self, "_portal_request", None)
        if not obj or not request:
            return "—"
        if not self._can_manage_portal_account(request):
            return "Read-only"
        if not obj.user_id:
            return self._portal_button(
                request,
                "campus_nexus_member_activate_portal_account",
                obj,
                "Activate Portal Account",
            )
        if obj.user.is_active:
            return format_html(
                "{}{}",
                self._portal_button(
                    request,
                    "campus_nexus_member_send_portal_setup_link",
                    obj,
                    "Resend Password Setup / Reset Link",
                    "btn-info",
                ),
                self._portal_button(
                    request,
                    "campus_nexus_member_disable_portal_account",
                    obj,
                    "Disable Portal Access",
                    "btn-danger",
                ),
            )
        return format_html(
            "{}{}",
            self._portal_button(
                request,
                "campus_nexus_member_enable_portal_account",
                obj,
                "Enable Portal Access",
                "btn-success",
            ),
            self._portal_button(
                request,
                "campus_nexus_member_send_portal_setup_link",
                obj,
                "Send Password Setup Link",
                "btn-info",
            ),
        )
    portal_account_actions.short_description = "Portal Account Actions"

    def linked_user_display(self, obj):
        if not obj or not obj.user_id:
            return "—"
        return obj.user.get_full_name() or obj.user.get_username()
    linked_user_display.short_description = "Linked User"

    def portal_username(self, obj):
        return obj.user.username if obj and obj.user_id else "—"
    portal_username.short_description = "Username"

    def portal_user_email(self, obj):
        return obj.user.email if obj and obj.user_id else "—"
    portal_user_email.short_description = "User Email"

    def portal_user_active_status(self, obj):
        if not obj or not obj.user_id:
            return "—"
        return "Active" if obj.user.is_active else "Inactive"
    portal_user_active_status.short_description = "User Active Status"

    def portal_last_login(self, obj):
        if not obj or not obj.user_id:
            return "—"
        return obj.user.last_login or "Never"
    portal_last_login.short_description = "Last Login"

    def portal_date_joined(self, obj):
        if not obj or not obj.user_id:
            return "—"
        return obj.user.date_joined
    portal_date_joined.short_description = "Date Joined"

    # Filter autocomplete ONLY for CabinetMember.member
    def get_search_results(self, request, queryset, search_term):
        queryset, use_distinct = super().get_search_results(request, queryset, search_term)

        assoc_admin = getattr(request.user, "association_admin", None)
        if not assoc_admin:
            return queryset, use_distinct

        assoc = assoc_admin.association
        model_name = request.GET.get("model_name")   # e.g. "cabinetmember"
        field_name = request.GET.get("field_name")   # e.g. "member"

        # Cabinet member selection: ONLY members who already have membership in this association
        if model_name == "cabinetmember" and field_name == "member":
            queryset = queryset.filter(memberships__association=assoc).distinct()
            return queryset, True

        # Everything else: keep normal access
        return queryset, use_distinct

@admin.register(Membership)
class MembershipAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("member", "association", "status", "joined_at", "subscription_anchor_date")
    ordering = ("-joined_at",)
    autocomplete_fields = ("member",)

    list_filter = (
        "status",
        "member__member_type",
        "member__faculty",
        "member__course",
        "joined_at",
    )
    search_fields = (
        "member__registration_number",
        "member__first_name",
        "member__last_name",
        "member__email",
        "member__phone",
        "association__name",    )

    class MembershipAdminForm(forms.ModelForm):
        class Meta:
            model = Membership
            fields = ("member", "association", "status", "subscription_anchor_date")

        def __init__(self, *args, **kwargs):
            self.request = kwargs.pop("request", None)
            super().__init__(*args, **kwargs)

            assoc_admin = getattr(getattr(self.request, "user", None), "association_admin", None)

            if assoc_admin:
                self.instance.association = assoc_admin.association
                if "association" in self.fields:
                    self.fields.pop("association")

            if "subscription_anchor_date" in self.fields:
                self.fields["subscription_anchor_date"].label = "Subscription start date"
                self.fields["subscription_anchor_date"].help_text = (
                    "Used to calculate subscription cycles. Leave blank to use today."
                )

        def clean(self):
            cleaned = super().clean()
            association = cleaned.get("association") or getattr(self.instance, "association", None)
            member = cleaned.get("member")

            if member and association:
                existing_in_association = Membership.objects.filter(
                    member=member,
                    association=association,
                )
                if self.instance.pk:
                    existing_in_association = existing_in_association.exclude(pk=self.instance.pk)
                if existing_in_association.exists():
                    raise ValidationError(
                        {
                            "member": (
                                "This member is already registered in this association. "
                                "Use the existing membership record instead of creating another one."
                            )
                        }
                    )

            if member and association and getattr(association, "faculty_id", None):
                if member.faculty_id != association.faculty_id:
                    raise ValidationError({
                        "member": (
                            "Member you are trying to add belongs to another faculty-based group. "
                            f"{member.full_name} is in {member.faculty}, while this association is in {association.faculty}."
                        )
                    })

                conflicting_faculty_membership = (
                    Membership.objects.filter(
                        member=member,
                        association__faculty__isnull=False,
                    )
                    .exclude(association=association)
                    .exclude(pk=self.instance.pk)
                    .select_related("association__faculty")
                    .first()
                )
                if conflicting_faculty_membership:
                    raise ValidationError(
                        {
                            "member": (
                                "Member you are trying to add already belongs to an academic association "
                                f"({conflicting_faculty_membership.association.name} - "
                                f"{conflicting_faculty_membership.association.faculty.name}). "
                                "A member can belong to only one academic association."
                            )
                        }
                    )

            return cleaned

    form = MembershipAdminForm
    readonly_fields = ("verification_token_display", "card_available_display", "verification_path_display")
    actions = ("rotate_verification_tokens",)

    def get_form(self, request, obj=None, change=False, **kwargs):
        Form = super().get_form(request, obj, change=change, **kwargs)

        class RequestInjectedForm(Form):
            def __init__(self, *args, **kw):
                kw["request"] = request
                super().__init__(*args, **kw)

        return RequestInjectedForm

    # -----------------------------
    # Permissions
    # -----------------------------
    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_association_admin(request)
            or self.is_dean(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        if self.is_dean(request):
            return False
        return request.user.is_superuser or self.is_association_admin(request)

    def has_change_permission(self, request, obj=None):
        if self.is_dean(request):
            return False
        return request.user.is_superuser or self.is_association_admin(request)

    def has_delete_permission(self, request, obj=None):
        if self.is_dean(request):
            return False
        return request.user.is_superuser or self.is_association_admin(request)

    # -----------------------------
    # Queryset scoping
    # -----------------------------
    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("member", "association")

        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return qs

        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin:
            return qs.filter(association=assoc_admin.association)

        return qs.none()

    # -----------------------------
    # Cleaner UI
    # -----------------------------
    def get_fieldsets(self, request, obj=None):
        """
        - On ADD: hide status (auto Active).
        - On CHANGE: show status (in case they suspend/discard later).
        - Show association field only to superuser/guild/dean.
        """
        fields = ["member", "subscription_anchor_date"]

        if obj is not None:
            fields.insert(1, "status")  # show status only on edit

        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            fields.insert(1, "association")

        if obj is not None:
            fields.extend(["card_available_display", "verification_token_display", "verification_path_display"])

        return (("Membership", {"fields": fields}),)

    # -----------------------------
    # Save behavior
    # -----------------------------
    def save_model(self, request, obj, form, change):
        is_new = obj.pk is None
        old_status = None
        if change and obj.pk:
            old_status = Membership.objects.filter(pk=obj.pk).values_list("status", flat=True).first()

        if self.is_association_admin(request) and not (request.user.is_superuser or self.is_guild_admin(request)):
            obj.association = request.user.association_admin.association

        if not obj.subscription_anchor_date:
            obj.subscription_anchor_date = timezone.localdate()

        # Auto status on create
        if is_new:
            obj.status = "active"

        super().save_model(request, obj, form, change)
        if is_new:
            action = "membership_created"
        elif old_status != obj.status:
            action = "membership_status_changed"
        else:
            action = "membership_updated"
        record_audit_event(
            actor=request.user,
            action=action,
            obj=obj,
            metadata={
                "old_status": old_status or "",
                "new_status": str(obj.status),
            },
        )

    def verification_token_display(self, obj):
        return obj.verification_token if obj else "—"
    verification_token_display.short_description = "Verification Token"

    def card_available_display(self, obj):
        if not obj:
            return "—"
        return "Yes" if membership_card_available(obj) else "No"
    card_available_display.short_description = "Card Available"

    def verification_path_display(self, obj):
        if not obj:
            return "—"
        return membership_verification_path(obj)
    verification_path_display.short_description = "Verification Path"

    @admin.action(description="Rotate selected membership verification tokens")
    def rotate_verification_tokens(self, request, queryset):
        if self.is_dean(request):
            self.message_user(request, "Deans cannot rotate verification tokens.", level=messages.ERROR)
            return
        rotated = 0
        for membership in queryset:
            if not request.user.is_superuser:
                assoc_admin = self.get_association_admin(request)
                if not assoc_admin or membership.association_id != assoc_admin.association_id:
                    continue
            rotate_membership_verification_token(membership=membership, actor=request.user)
            rotated += 1
        self.message_user(request, f"Verification tokens rotated: {rotated}.", level=messages.SUCCESS)


@admin.register(MembershipApplication)
class MembershipApplicationAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = (
        "member",
        "registration_number",
        "association",
        "association_category",
        "member_faculty",
        "status",
        "payment_status",
        "applied_at",
        "reviewed_at",
    )
    list_filter = ("status", "association", "applied_at", "association__faculty")
    search_fields = (
        "member__first_name",
        "member__last_name",
        "member__registration_number",
        "member__email",
        "association__name",
    )
    ordering = ("-applied_at",)
    autocomplete_fields = ("member", "association")
    readonly_fields = (
        "member",
        "association",
        "membership",
        "charge",
        "status",
        "applied_at",
        "reviewed_at",
        "reviewed_by",
        "created_at",
        "updated_at",
        "association_category",
        "member_faculty",
        "member_course",
        "eligibility_status",
        "required_membership_fee",
        "payment_status",
        "payment_amount",
        "payment_paid",
        "payment_balance",
    )
    actions = ("approve_selected", "reject_selected")

    fieldsets = (
        ("Member", {"fields": ("member", "member_faculty", "member_course")}),
        ("Association", {"fields": ("association", "association_category")}),
        ("Eligibility", {"fields": ("eligibility_status",)}),
        ("Application", {"fields": ("status", "applied_at", "reviewed_by", "reviewed_at")}),
        (
            "Finance",
            {
                "fields": (
                    "required_membership_fee",
                    "charge",
                    "payment_status",
                    "payment_amount",
                    "payment_paid",
                    "payment_balance",
                )
            },
        ),
        ("Review", {"fields": ("rejection_reason",)}),
        ("System", {"fields": ("membership", "created_at", "updated_at")}),
    )

    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        if self.is_dean(request) or self.is_guild_admin(request):
            return False
        if request.user.is_superuser:
            return True
        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False
        if obj is not None:
            return obj.association_id == assoc_admin.association_id
        return True

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related(
            "member",
            "member__faculty",
            "member__course",
            "association",
            "association__faculty",
            "charge",
            "reviewed_by",
        )
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return qs
        assoc_admin = self.get_association_admin(request)
        if assoc_admin:
            return qs.filter(association=assoc_admin.association)
        return qs.none()

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if self.is_dean(request) or self.is_guild_admin(request):
            fields.append("rejection_reason")
        return tuple(fields)

    def registration_number(self, obj):
        return obj.member.registration_number or "—"

    def association_category(self, obj):
        return "Academic" if obj.association.faculty_id else "Non-Academic"

    def member_faculty(self, obj):
        return obj.member.faculty or "—"

    def member_course(self, obj):
        return obj.member.course or "—"

    def eligibility_status(self, obj):
        from campus_nexus.services.membership_eligibility import check_membership_eligibility

        eligibility = check_membership_eligibility(
            obj.member,
            obj.association,
            ignored_application_id=obj.pk,
        )
        if eligibility.is_eligible or obj.status in {
            MembershipApplication.STATUS_APPROVED_PENDING_PAYMENT,
            MembershipApplication.STATUS_ACTIVE,
        }:
            return "Eligible"
        return eligibility.eligibility_reason or "Not eligible"

    def required_membership_fee(self, obj):
        try:
            return get_required_membership_fee(obj.association).amount
        except MembershipApplicationError as exc:
            return exc.message

    def payment_status(self, obj):
        return obj.charge.status if obj.charge_id else "not_generated"

    def payment_amount(self, obj):
        return obj.charge.amount_due if obj.charge_id else "—"

    def payment_paid(self, obj):
        return obj.charge.amount_paid_total if obj.charge_id else "—"

    def payment_balance(self, obj):
        return obj.charge.balance if obj.charge_id else "—"

    @admin.action(description="Approve selected membership applications")
    def approve_selected(self, request, queryset):
        approved = 0
        failed = 0
        for application in queryset:
            if not request.user.is_superuser:
                assoc_admin = self.get_association_admin(request)
                if not assoc_admin or application.association_id != assoc_admin.association_id:
                    failed += 1
                    continue
            try:
                approve_membership_application(application=application, reviewed_by=request.user)
                approved += 1
            except MembershipApplicationError as exc:
                failed += 1
                self.message_user(request, f"{application}: {exc.message}", level=messages.ERROR)
        self.message_user(request, f"Approved: {approved}. Failed: {failed}.", level=messages.SUCCESS)

    @admin.action(description="Reject selected membership applications")
    def reject_selected(self, request, queryset):
        rejected = 0
        failed = 0
        for application in queryset:
            if not request.user.is_superuser:
                assoc_admin = self.get_association_admin(request)
                if not assoc_admin or application.association_id != assoc_admin.association_id:
                    failed += 1
                    continue
            try:
                reject_membership_application(
                    application=application,
                    reviewed_by=request.user,
                    reason=application.rejection_reason,
                )
                rejected += 1
            except MembershipApplicationError as exc:
                failed += 1
                self.message_user(request, f"{application}: {exc.message}", level=messages.ERROR)
        self.message_user(request, f"Rejected: {rejected}. Failed: {failed}.", level=messages.SUCCESS)

@admin.register(Cabinet)
class CabinetAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    inlines = [CabinetMemberInline]
    list_display = ("association", "year")
    search_fields = ("year", "association__name")
    list_filter = ("association",)

    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        if self.is_dean(request):
            return False
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_association_admin(request)

    def has_change_permission(self, request, obj=None):
        if self.is_dean(request):
            return obj is None  # allow list view only
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_association_admin(request)

    def has_delete_permission(self, request, obj=None):
        if self.is_dean(request):
            return False
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_association_admin(request)

    def get_exclude(self, request, obj=None):
        excluded = list(super().get_exclude(request, obj) or ())
        if self.is_association_admin(request) and not self.is_guild_admin(request):
            excluded.append("association")
        return tuple(excluded)

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        # Superuser/Guild/Dean: view all cabinets
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return qs

        # Association admin: only own association
        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin:
            return qs.filter(association=assoc_admin.association)

        return qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "association" and self.is_association_admin(request) and not self.is_guild_admin(request):
            assoc = request.user.association_admin.association
            kwargs["queryset"] = Association.objects.filter(id=assoc.id)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        # Dean: everything readonly
        if self.is_dean(request) and not request.user.is_superuser:
            return [f.name for f in self.model._meta.fields]

        if self.is_association_admin(request) and not self.is_guild_admin(request):
            return ("association",)

        return super().get_readonly_fields(request, obj)

    def save_model(self, request, obj, form, change):
        if self.is_association_admin(request) and not (request.user.is_superuser or self.is_guild_admin(request)):
            obj.association = request.user.association_admin.association
        super().save_model(request, obj, form, change)

class AssociationListFilter(admin.SimpleListFilter, CheckUserIdentityMixin):
    title = "Association"
    parameter_name = "association"

    def lookups(self, request, model_admin):
        if self.is_association_admin(request):
            assoc = request.user.association_admin.association
            return [(assoc.id, assoc.name)]
        return []

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(association__id=self.value())
        return queryset

@admin.register(CabinetMember)
class CabinetMemberAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("cabinet", "member", "role")
    list_filter = ("role", "cabinet__association", "cabinet__year")
    ordering = ("-cabinet__year", "role")
    autocomplete_fields = ("member", "cabinet")

    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        if self.is_dean(request):
            return False
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_association_admin(request)

    def has_change_permission(self, request, obj=None):
        if self.is_dean(request):
            return obj is None
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_association_admin(request)

    def has_delete_permission(self, request, obj=None):
        if self.is_dean(request):
            return False
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_association_admin(request)

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("cabinet", "cabinet__association", "member")

        # Superuser/Guild/Dean: all
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return qs

        # Association admin: only their association
        if assoc_admin := self.get_association_admin(request):
            return qs.filter(cabinet__association=assoc_admin.association)

        return qs.none()
    
    
SUB_FIELDS = (
    "duration_months",
    "grace_days",
    # "reminder_days_before_due",
    "max_missed_cycles",
    "allow_installments",
)


class FeeAdminForm(forms.ModelForm):
    """
    - For Association Admins: association field is removed and auto-set in admin.save_model()
    - Subscription rules enforced only when fee_type == 'subscription'
    """

    class Meta:
        model = Fee
        fields = "__all__"
        exclude = ("reminder_days_before_due",)

    def __init__(self, *args, **kwargs):
        self.request = kwargs.pop("request", None)
        super().__init__(*args, **kwargs)

        # Help texts
        help_texts = {
            "duration_months": "Subscription only. E.g. 4 means pay every 4 months. 12 means yearly.",
            "grace_days": "Subscription only. Extra days after due date before marking overdue.",
            "reminder_days_before_due": "Subscription only. Example: [14, 3] sends reminders 14 and 3 days before due.",
            "max_missed_cycles": "Subscription only. After this many missed cycles, member can be marked inactive.",
            "allow_installments": "Subscription only. Allow partial payments to clear the charge.",
        }
        for field_name, text in help_texts.items():
            if field_name in self.fields:
                self.fields[field_name].help_text = text

        # If association admin: remove association field (since they are already inside their association)
        user = getattr(self.request, "user", None)
        assoc_admin = getattr(user, "association_admin", None) if user else None
        if assoc_admin and "association" in self.fields:
            self.fields.pop("association")

        # These are policy fields: avoid field-level "required" errors when hidden by JS.
        for field_name in SUB_FIELDS:
            if field_name in self.fields:
                self.fields[field_name].required = False

        fee_type = self._selected_fee_type()
        if fee_type == "membership":
            for f in SUB_FIELDS:
                if f in self.fields:
                    self.fields[f].required = False

    def _selected_fee_type(self):
        if self.is_bound:
            return self.data.get(self.add_prefix("fee_type"))
        return self.initial.get("fee_type") or getattr(self.instance, "fee_type", None)

    def clean(self):
        cleaned = super().clean()
        fee_type = cleaned.get("fee_type") or self._selected_fee_type()

        if fee_type == "subscription":
            duration = cleaned.get("duration_months") or 0
            if duration <= 0:
                raise ValidationError({
                    "duration_months": "Required for Subscription. Enter months (e.g. 4 or 12)."
                })

            missed = cleaned.get("max_missed_cycles")
            if missed is None or missed < 1:
                raise ValidationError({
                    "max_missed_cycles": "Required for Subscription. Must be at least 1."
                })

            if "reminder_days_before_due" in self.fields:
                days = cleaned.get("reminder_days_before_due") or []
                if not isinstance(days, list) or any((not isinstance(x, int) or x < 0) for x in days):
                    raise ValidationError({
                        "reminder_days_before_due": "Enter a JSON list of non-negative integers. Example: [14, 3]."
                    })
            else:
                cleaned["reminder_days_before_due"] = cleaned.get("reminder_days_before_due") or []

        else:
            # membership fee: reset subscription policy fields to safe defaults
            cleaned["duration_months"] = 0
            cleaned["grace_days"] = 0
            cleaned["reminder_days_before_due"] = []
            cleaned["max_missed_cycles"] = 0
            cleaned["allow_installments"] = True

        return cleaned


@admin.register(Fee)
class FeeAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    form = FeeAdminForm

    list_display = ("association", "fee_type", "amount", "duration_months", "created_at")
    list_filter = ("fee_type", "association", "created_at")
    ordering = ("-created_at",)
    search_fields = ("association__name", "fee_type")
    readonly_fields = ("created_at",)

    class Media:
        js = ("js/fee_form.js",)

    # ---- Inject request into the form (so it can hide association field) ----
    def get_form(self, request, obj=None, **kwargs):
        Form = super().get_form(request, obj, **kwargs)

        class RequestInjectedForm(Form):
            def __init__(self, *args, **kw):
                kw["request"] = request
                super().__init__(*args, **kw)

        return RequestInjectedForm

    # ---- Permissions ----
    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        if self.is_dean(request):
            return False
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_association_admin(request)

    def has_change_permission(self, request, obj=None):
        if self.is_dean(request):
            return obj is None
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_association_admin(request)

    def has_delete_permission(self, request, obj=None):
        if self.is_dean(request):
            return False
        return request.user.is_superuser or self.is_guild_admin(request)

    # ---- Fields shown ----
    def get_fields(self, request, obj=None):
        fields = ["association", "fee_type", "amount"] + list(SUB_FIELDS) + ["created_at"]

        # Association admin should NOT see association field
        if self.is_association_admin(request) and not (request.user.is_superuser or self.is_guild_admin(request)):
            if "association" in fields:
                fields.remove("association")

        return fields

    # ---- Scoping ----
    def get_queryset(self, request):
        qs = super().get_queryset(request)

        # Superuser/Guild/Dean: see all
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return qs

        # Association admin: only own association
        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin:
            return qs.filter(association=assoc_admin.association)

        return qs.none()

    # ---- Auto-set association ----
    def save_model(self, request, obj, form, change):
        old_obj = None
        if change and obj.pk:
            old_obj = Fee.objects.filter(pk=obj.pk).first()

        if self.is_association_admin(request) and not (request.user.is_superuser or self.is_guild_admin(request)):
            obj.association = request.user.association_admin.association
        super().save_model(request, obj, form, change)
        record_audit_event(
            actor=request.user,
            action="fee_updated" if change else "fee_created",
            obj=obj,
            metadata={
                "fee_type": str(obj.fee_type),
                "amount": str(obj.amount),
                "previous_amount": str(old_obj.amount) if old_obj else "",
            },
        )

    def delete_model(self, request, obj):
        record_audit_event(
            actor=request.user,
            action="fee_deleted",
            obj=obj,
            metadata={"fee_type": str(obj.fee_type), "amount": str(obj.amount)},
        )
        super().delete_model(request, obj)

@admin.register(Charge)
class ChargeAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    """
    Charges are system-generated “what a member owes”.
    Payments attach to charges and clear them partially/fully.

    - Association admins can view charges for their association only.
    - Superuser can view all + edit if necessary.
    - Includes changelist buttons to send reminders.
    """

    change_list_template = "admin/campus_nexus/charge/change_list.html"

    list_display = (
        "member_name",
        "association",
        "fee",
        "purpose",
        "period",
        "amount_due",
        "amount_paid_col",
        "balance_col",
        "status",
        "bill_link",
        "due_date",
        "is_overdue",
    )
    list_filter = (
        "status",
        "is_overdue",
        "purpose",
        "fee__fee_type",
        "bill_membership__bill",
        "association",
    )
    search_fields = (
        "membership__member__registration_number",
        "membership__member__first_name",
        "membership__member__last_name",
        "membership__member__email",
        "association__name",
        "bill_membership__bill__title",
    )
    ordering = ("-due_date", "-created_at")

    readonly_fields = (
        "created_at",
        "created_by",
        "association",
        "membership",
        "fee",
        "bill_membership",
        "purpose",
        "title",
        "description",
        "amount_due",
        "due_date",
        "period_start",
        "period_end",
        "status",
        "is_overdue",
    )

    actions = ["send_subscription_reminders_selected"]

    # ---------------------------
    # Permissions (privacy lock)
    # ---------------------------
    def has_module_permission(self, request):
        return request.user.is_superuser or bool(self.is_association_admin(request))

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        # charges are system-generated; superuser only
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        # avoid tampering
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    # ---------------------------
    # Custom button URLs (views)
    # ---------------------------
    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "send-reminders/",
                self.admin_site.admin_view(self.send_reminders_view),
                name="campus_nexus_charge_send_reminders",
            )
        ]
        return custom + urls

    def send_reminders_view(self, request):
        """
        Changelist buttons hit this endpoint.
        scope can be: due_soon | overdue
        """
        if not (request.user.is_superuser or (self.is_association_admin(request) and self.has_view_permission(request))):
            self.message_user(request, "You are not allowed to perform this action.", level=messages.ERROR)
            return redirect("..")

        scope = request.GET.get("scope", "due_soon")
        today = timezone.localdate()
        due_soon_cutoff = today + timedelta(days=3)

        qs = Charge.objects.select_related("membership__member", "association", "fee").annotate(
            paid_total=Sum("payments__amount_paid", filter=Q(payments__status="recorded"))
        )

        # scope data to association admin
        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin and not request.user.is_superuser:
            assoc_id = assoc_admin.association_id

            # keep status/overdue fresh & ensure current cycle exists (your existing behavior)
            recompute_overdue_flags_for_association(assoc_id)
            for m in assoc_admin.association.memberships.all().select_related("association"):
                ensure_current_subscription_charge(m)

            qs = qs.filter(association_id=assoc_id)

        # only subscription charges that are not cleared
        qs = qs.filter(
            purpose="subscription_fee",
            status__in=["unpaid", "partial"],
            due_date__isnull=False,
        )

        if scope == "overdue":
            qs = qs.filter(due_date__lt=today)
            title = "overdue"
        else:
            qs = qs.filter(due_date__gte=today, due_date__lte=due_soon_cutoff)
            title = "due in 3 days"

        sent = 0
        missing = 0

        for c in qs:
            # extra safety: ignore if cleared by any chance
            if c.balance <= 0:
                continue

            days_left = (c.due_date - today).days
            ok = send_subscription_reminder_email(
                member=c.membership.member,
                association=c.association,
                charge=c,
                days_left=days_left,
            )
            if ok:
                sent += 1
            else:
                missing += 1

        self.message_user(
            request,
            f"Reminder run complete ({title}). Emails sent: {sent}. Missing member email: {missing}.",
            level=messages.SUCCESS,
        )
        return redirect("..")

    # ---------------------------
    # Queryset scoping
    # ---------------------------
    def get_queryset(self, request):
        qs = (
            super()
            .get_queryset(request)
            .select_related("membership", "membership__member", "association", "fee")
            .annotate(paid_total=Sum("payments__amount_paid", filter=Q(payments__status="recorded")))
        )

        if request.user.is_superuser:
            return qs

        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin:
            # Keep fresh for their association, once per request
            if not getattr(request, "charges_are_current", False):
                recompute_overdue_flags_for_association(assoc_admin.association_id)

                # Ensure current cycle exists (you already do this)
                if get_subscription_fee(assoc_admin.association_id):
                    for m in assoc_admin.association.memberships.all().select_related("association"):
                        ensure_current_subscription_charge(m)
                request.charges_are_current = True

            return qs.filter(association=assoc_admin.association)

        return qs.none()

    # ---------------------------
    # Columns helpers
    # ---------------------------
    def member_name(self, obj):
        return obj.membership.member.full_name
    member_name.short_description = "Member"

    def period(self, obj):
        if obj.period_start and obj.period_end:
            return f"{obj.period_start} → {obj.period_end}"
        return "—"
    period.short_description = "Period"

    def amount_paid_col(self, obj):
        return f"{obj.amount_paid_total}"
    amount_paid_col.short_description = "Paid"

    def balance_col(self, obj):
        bal = obj.balance
        if bal <= 0:
            return format_html("<b style='color:green;'>0</b>")
        return format_html("<b style='color:#b45309;'>{}</b>", bal)
    balance_col.short_description = "Balance"

    def bill_link(self, obj):
        if obj.bill_membership:
            return obj.bill_membership.bill.title
        return "—"
    bill_link.short_description = "Bill"
    bill_link.admin_order_field = 'bill_membership__bill__title'

    # ---------------------------
    # Admin action (selected)
    # ---------------------------
    @admin.action(description="Send subscription reminder email (selected)")
    def send_subscription_reminders_selected(self, request, queryset):
        today = timezone.localdate()
        sent = 0
        missing = 0

        for c in queryset.select_related("membership__member", "association"):
            if c.purpose != "subscription_fee":
                continue
            if not c.due_date:
                continue
            if c.balance <= 0:
                continue

            days_left = (c.due_date - today).days
            ok = send_subscription_reminder_email(
                member=c.membership.member,
                association=c.association,
                charge=c,
                days_left=days_left,
            )
            if ok:
                sent += 1
            else:
                missing += 1

        self.message_user(
            request,
            f"Selected reminders sent: {sent}. Members missing email: {missing}.",
            level=messages.SUCCESS,
        )
class PaymentAdminForm(forms.ModelForm):
    """
    Treasurer UX:
    - Always pick Membership
    - Either pick Fee (recommended)
    - OR fill custom fields (event/merch/donation/other)
    Charge is created automatically.
    """

    # Extra fields for custom charges
    purpose = forms.ChoiceField(choices=Charge.PURPOSE_CHOICES, required=False)
    title = forms.CharField(required=False)
    amount_due = forms.DecimalField(required=False, max_digits=12, decimal_places=2)
    due_date = forms.DateField(required=False)

    class Meta:
        model = Payment
        # Exclude charge — it is auto-created
        fields = (
            "membership",
            "fee",
            "amount_paid",
            "paid_at",
            "payment_method",
            "reference_code",
            "receipt_image",
            "note",
            "status",
        )
        help_texts = {
            "payment_method": "Record cash only after payment has physically been received and verified.",
            "reference_code": "Leave blank to generate a unique Campus Nexus payment reference.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # A saved payment keeps its charge, so what it was for is shown but can't be retyped.
        charge = self.instance.charge if self.instance.charge_id else None
        if charge:
            for name in ("purpose", "title", "amount_due", "due_date"):
                if name in self.fields:
                    self.fields[name].initial = getattr(charge, name)
                    self.fields[name].disabled = True

    def clean(self):
        cleaned = super().clean()

        membership = cleaned.get("membership")
        fee = cleaned.get("fee")

        # Custom inputs
        purpose = self.cleaned_data.get("purpose")
        title = self.cleaned_data.get("title")
        amount_due = self.cleaned_data.get("amount_due")
        due_date = self.cleaned_data.get("due_date")

        if not membership:
            raise ValidationError({"membership": "Membership is required."})

        # If fee is selected, ignore custom fields
        if fee:
            # Optional: ensure fee belongs to same association
            if fee.association_id != membership.association_id:
                raise ValidationError({"fee": "Selected fee must belong to the same association as the membership."})
            return cleaned
        
        if fee and fee.fee_type == "subscription" and (fee.duration_months or 0) <= 0:
            raise ValidationError({"fee": "Subscription fee must have duration_months set (e.g. 4 for Coder's, 12 for FOSSA)."})


        # No fee selected, then user must provide custom charge info
        if not purpose:
            raise ValidationError({"purpose": "Select what this payment is for (event/merch/donation/other)."})
        if not amount_due:
            raise ValidationError({"amount_due": "Enter the total amount due for this item."})
        if not title:
            raise ValidationError({"title": "Enter a title (e.g., Dinner Ticket, Hoodie, Donation)."})
        # due_date optional

        return cleaned

@admin.register(Payment)
class PaymentAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    form = PaymentAdminForm

    list_display = ("membership", "paid_at", "fee", "amount_paid", "status")
    ordering = ("-paid_at",)
    search_fields = (
        "membership__member__registration_number",
        "membership__member__first_name",
        "membership__member__last_name",
        "membership__member__email",
        "fee__association__name",
    )
    list_select_related = ("membership", "membership__member", "fee", "charge")

    def get_list_filter(self, request):
        """
        Assoc admins don't need (fee__association) filter because they are already scoped.
        Superuser can keep it for global reporting.
        """
        if request.user.is_superuser:
            return ("paid_at", "status", "fee__association")
        return ("paid_at", "status")

    # ---------------------------
    # Permissions (privacy lock)
    # ---------------------------
    def has_module_permission(self, request):
        # Only superuser + association admins see Payments module at all
        return request.user.is_superuser or bool(self.is_association_admin(request))

    def has_view_permission(self, request, obj=None):
        # Dean/Guild: no access at all (also blocks direct URL access)
        if self.is_dean(request) or self.is_guild_admin(request):
            return False

        if request.user.is_superuser:
            return True

        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False

        # Object-level: only own association
        if obj is not None:
            return obj.membership.association_id == assoc_admin.association_id
        return True

    def has_add_permission(self, request):
        if self.is_dean(request) or self.is_guild_admin(request):
            return False
        return request.user.is_superuser or bool(self.is_association_admin(request))

    def has_change_permission(self, request, obj=None):
        if self.is_dean(request) or self.is_guild_admin(request):
            return False

        if request.user.is_superuser:
            return True

        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False

        if obj is not None:
            return obj.membership.association_id == assoc_admin.association_id
        return True

    def has_delete_permission(self, request, obj=None):
        if self.is_dean(request) or self.is_guild_admin(request):
            return False

        if request.user.is_superuser:
            return True

        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False

        if obj is not None:
            return obj.membership.association_id == assoc_admin.association_id
        return True

    # ---------------------------
    # Scoping
    # ---------------------------
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # Only association admins get scoped choices
        if self.is_association_admin(request) and not request.user.is_superuser:
            assoc = request.user.association_admin.association

            if db_field.name == "membership":
                kwargs["queryset"] = Membership.objects.filter(association=assoc)

            if db_field.name == "fee":
                kwargs["queryset"] = Fee.objects.filter(association=assoc)

        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related(
            "membership", "membership__member", "fee", "charge"
        )

        # Superuser: everything
        if request.user.is_superuser:
            return qs

        # Dean/Guild: nothing (even if they guess the URL)
        if self.is_dean(request) or self.is_guild_admin(request):
            return qs.none()

        # Association admin: only own association
        if assoc_admin := self.get_association_admin(request):
            return qs.filter(membership__association=assoc_admin.association)

        return qs.none()

    # ---------------------------
    # Save + auto charge + email
    # ---------------------------
    @transaction.atomic
    def save_model(self, request, obj, form, change):
        """
        Auto-create or reuse Charge based on the form:
        - If fee selected → reuse/create fee charge (subscription -> current cycle)
        - Else → create a custom charge (event/merch/donation/other)
        """
        old_status = None
        if change and obj.pk:
            old_status = Payment.objects.filter(pk=obj.pk).values_list("status", flat=True).first()

        # HARD SAFETY: association admins can only record for their association
        if not request.user.is_superuser:
            assoc_admin = self.get_association_admin(request)
            if not assoc_admin:
                raise PermissionDenied("You are not allowed to record payments.")
            if obj.membership.association_id != assoc_admin.association_id:
                raise PermissionDenied("You can only record payments for your association.")

        # Always record who entered it
        if not obj.recorded_by_id:
            obj.recorded_by = request.user

        membership = obj.membership
        fee = obj.fee

        if not obj.charge_id:
            if fee:
                charge = get_or_create_charge_for_fee(
                    membership=membership,
                    fee=fee,
                    user=request.user,
                )
            else:
                charge = create_charge_custom(
                    membership=membership,
                    purpose=form.cleaned_data.get("purpose"),
                    title=form.cleaned_data.get("title"),
                    amount_due=form.cleaned_data.get("amount_due"),
                    due_date=form.cleaned_data.get("due_date"),
                    description=form.cleaned_data.get("note") or "",
                    user=request.user,
                )
            obj.charge = charge

        obj.full_clean()
        super().save_model(request, obj, form, change)

        # Recompute charge status after saving payment
        if obj.charge_id:
            from campus_nexus.services.membership_application import sync_membership_payment_state_for_charge

            sync_membership_payment_state_for_charge(charge=obj.charge, actor=request.user)

        # Email notification after commit
        transaction.on_commit(lambda: send_payment_recorded_email(
            member=obj.membership.member,
            association=obj.membership.association,
            payment=obj,
            charge=obj.charge,
        ))
        record_audit_event(
            actor=request.user,
            action="payment_recorded" if not change else "payment_updated",
            obj=obj,
            metadata={
                "amount_paid": str(obj.amount_paid),
                "status": str(obj.status),
                "charge_id": str(obj.charge_id or ""),
            },
        )
        if old_status != "reversed" and obj.status == "reversed":
            record_audit_event(
                actor=request.user,
                action="payment_reversed",
                obj=obj,
                metadata={"previous_status": str(old_status or "")},
            )


@admin.register(Expense)
class ExpenseAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = (
        "title",
        "association",
        "category",
        "amount",
        "spent_at",
        "payment_method",
        "status",
    )
    ordering = ("-spent_at", "-recorded_at")
    search_fields = (
        "title",
        "payee",
        "reference_code",
        "description",
        "note",
        "association__name",
    )
    list_select_related = ("association", "recorded_by", "approved_by")
    readonly_fields = ("recorded_at", "recorded_by")

    def get_list_filter(self, request):
        if request.user.is_superuser:
            return ("status", "category", "payment_method", "association", "spent_at")
        return ("status", "category", "payment_method", "spent_at")

    def has_module_permission(self, request):
        return request.user.is_superuser or bool(self.is_association_admin(request))

    def has_view_permission(self, request, obj=None):
        if self.is_dean(request) or self.is_guild_admin(request):
            return False

        if request.user.is_superuser:
            return True

        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False

        if obj is not None:
            return obj.association_id == assoc_admin.association_id
        return True

    def has_add_permission(self, request):
        if self.is_dean(request) or self.is_guild_admin(request):
            return False
        return request.user.is_superuser or bool(self.is_association_admin(request))

    def has_change_permission(self, request, obj=None):
        if self.is_dean(request) or self.is_guild_admin(request):
            return False

        if request.user.is_superuser:
            return True

        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False

        if obj is not None:
            return obj.association_id == assoc_admin.association_id
        return True

    def has_delete_permission(self, request, obj=None):
        if self.is_dean(request) or self.is_guild_admin(request):
            return False

        if request.user.is_superuser:
            return True

        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False

        if obj is not None:
            return obj.association_id == assoc_admin.association_id
        return True

    def get_fields(self, request, obj=None):
        fields = [
            "association",
            "title",
            "category",
            "amount",
            "spent_at",
            "payee",
            "payment_method",
            "reference_code",
            "receipt_image",
            "description",
            "note",
            "status",
            "approved_by",
            "recorded_at",
            "recorded_by",
        ]

        if self.is_association_admin(request) and not request.user.is_superuser:
            fields.remove("association")
            fields.remove("approved_by")

        return fields

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if self.is_association_admin(request) and not request.user.is_superuser:
            assoc = request.user.association_admin.association
            if db_field.name == "association":
                kwargs["queryset"] = Association.objects.filter(id=assoc.id)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("association", "recorded_by", "approved_by")

        if request.user.is_superuser:
            return qs

        if self.is_dean(request) or self.is_guild_admin(request):
            return qs.none()

        if assoc_admin := self.get_association_admin(request):
            return qs.filter(association=assoc_admin.association)

        return qs.none()

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser:
            assoc_admin = self.get_association_admin(request)
            if not assoc_admin:
                raise PermissionDenied("You are not allowed to record expenses.")
            obj.association = assoc_admin.association
        elif not obj.association_id:
            raise ValidationError("Association is required.")

        if not obj.recorded_by_id:
            obj.recorded_by = request.user

        super().save_model(request, obj, form, change)
        record_audit_event(
            actor=request.user,
            action="expense_updated" if change else "expense_recorded",
            obj=obj,
            metadata={
                "amount": str(obj.amount),
                "category": str(obj.category),
                "status": str(obj.status),
            },
        )

    def delete_model(self, request, obj):
        record_audit_event(
            actor=request.user,
            action="expense_deleted",
            obj=obj,
            metadata={
                "amount": str(obj.amount),
                "category": str(obj.category),
            },
        )
        super().delete_model(request, obj)


class EventAdminForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = "__all__"

    def clean_poster(self):
        poster = self.cleaned_data.get("poster")
        return prepare_poster(poster) if isinstance(poster, UploadedFile) else poster


@admin.register(Event)
class EventAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    form = EventAdminForm
    list_display = ("poster_thumb", "title", "association", "event_date", "created_at", "venue", "posted_by")
    list_filter = (AssociationListFilter, "event_date")
    search_fields = ("title", "venue", "association__name")
    list_display_links = ("title",)
    ordering = ("-created_at",)
    exclude = ("id",)

    @admin.display(description="Poster")
    def poster_thumb(self, obj):
        if not obj.poster:
            return "—"
        return format_html('<img src="{}" alt="" style="width:36px;height:36px;object-fit:cover;border-radius:8px;">', obj.poster.url)

    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        # Dean remains view-only
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_association_admin(request)
        )

    def has_change_permission(self, request, obj=None):
        if request.user.is_superuser or self.is_guild_admin(request):
            return True
        if self.is_dean(request):
            return False
        if not self.is_association_admin(request):
            return False
        if obj is None:
            return True  # allow access to list page
        assoc = request.user.association_admin.association
        return obj.association_id == assoc.id

    def has_delete_permission(self, request, obj=None):
        if request.user.is_superuser or self.is_guild_admin(request):
            return True
        if self.is_dean(request):
            return False
        if not self.is_association_admin(request):
            return False
        if obj is None:
            return False
        assoc = request.user.association_admin.association
        return obj.association_id == assoc.id

    # Everyone can view all events (system-wide feed)
    def get_queryset(self, request):
        return super().get_queryset(request)

    # Association admins should not choose association manually
    def get_exclude(self, request, obj=None):
        excluded = list(super().get_exclude(request, obj) or ())
        if self.is_association_admin(request) and not self.is_guild_admin(request):
            excluded.append("association")
        return tuple(excluded)
    
    def get_readonly_fields(self, request, obj=None):
        if self.is_association_admin(request) and obj:
            assoc = request.user.association_admin.association
            if obj.association_id != assoc.id:
                return [f.name for f in self.model._meta.fields]
        return super().get_readonly_fields(request, obj)


    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        assoc_admin = getattr(request.user, "association_admin", None)

        # Lock association for association admins
        if db_field.name == "association" and assoc_admin and not self.is_guild_admin(request):
            assoc = assoc_admin.association
            kwargs["queryset"] = Association.objects.filter(id=assoc.id)

        # Key fix: posted_by must be a Membership in the same association
        if db_field.name == "posted_by" and assoc_admin and not self.is_guild_admin(request):
            assoc = assoc_admin.association
            kwargs["queryset"] = Membership.objects.filter(association=assoc)

        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        assoc_admin = getattr(request.user, "association_admin", None)

        # Association admin: force event association
        if assoc_admin and not (request.user.is_superuser or self.is_guild_admin(request)):
            obj.association = assoc_admin.association

        # Server-side validation: posted_by must belong to obj.association
        if obj.posted_by_id and obj.posted_by.association_id != obj.association_id:
            raise ValidationError({"posted_by": "Choose someone from the same association as the event."})

        super().save_model(request, obj, form, change)


@admin.register(EventRegistration)
class EventRegistrationAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("member", "event", "association", "status", "registered_at", "cancelled_at")
    list_filter = ("status", "event__association", "registered_at")
    search_fields = (
        "member__first_name",
        "member__last_name",
        "member__registration_number",
        "event__title",
        "event__association__name",
    )
    list_select_related = ("member", "event", "event__association")
    readonly_fields = (
        "event",
        "member",
        "status",
        "registered_at",
        "cancelled_at",
        "transition_version",
        "created_at",
        "updated_at",
    )

    def association(self, obj):
        return obj.event.association
    association.short_description = "Association"
    association.admin_order_field = "event__association__name"

    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        )

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return True
        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False
        if obj is not None:
            return obj.event.association_id == assoc_admin.association_id
        return True

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("member", "event", "event__association")
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return qs
        assoc_admin = self.get_association_admin(request)
        if assoc_admin:
            return qs.filter(event__association_id=assoc_admin.association_id)
        return qs.none()


@admin.register(AuditLog)
class AuditLogAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("created_at", "action", "model_name", "object_repr", "actor", "association")
    list_filter = ("action", "model_name", "association", "created_at")
    search_fields = ("object_repr", "object_id", "actor__username", "association__name")
    readonly_fields = (
        "created_at",
        "action",
        "model_name",
        "object_id",
        "object_repr",
        "actor",
        "association",
        "metadata",
    )
    ordering = ("-created_at",)

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Feedback)
class FeedbackAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("subject", "category", "status", "association", "member", "submitted_at", "responded_at")
    list_filter = ("status", "category", "association", "submitted_at")
    search_fields = (
        "subject",
        "message",
        "member__email",
        "member__registration_number",
        "member__first_name",
        "member__last_name",
        "submitted_by__username",
    )
    readonly_fields = (
        "submitted_at",
        "updated_at",
        "submitted_by",
        "association",
        "member",
        "subject",
        "message",
        "responded_by",
        "responded_at",
    )
    fields = (
        "association",
        "member",
        "category",
        "subject",
        "message",
        "status",
        "admin_response",
        "responded_by",
        "responded_at",
        "submitted_by",
        "submitted_at",
        "updated_at",
    )
    list_select_related = ("association", "member", "submitted_by", "responded_by")

    def has_module_permission(self, request):
        return request.user.is_superuser or self.is_association_admin(request) or self.is_dean(request) or self.is_guild_admin(request)

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser or self.is_dean(request) or self.is_guild_admin(request):
            return True
        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False
        if obj is not None:
            return obj.association_id == assoc_admin.association_id
        return True

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        if self.is_dean(request) or self.is_guild_admin(request):
            return False
        assoc_admin = self.get_association_admin(request)
        if not assoc_admin:
            return False
        if obj is not None:
            return obj.association_id == assoc_admin.association_id
        return True

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("association", "member", "submitted_by", "responded_by")
        if request.user.is_superuser or self.is_dean(request) or self.is_guild_admin(request):
            return qs
        assoc_admin = self.get_association_admin(request)
        if assoc_admin:
            return qs.filter(association_id=assoc_admin.association_id)
        return qs.none()

    def save_model(self, request, obj, form, change):
        from campus_nexus.services.member_feedback import apply_admin_feedback_update

        if not change or not obj.pk:
            super().save_model(request, obj, form, change)
            return
        old = Feedback.objects.get(pk=obj.pk)
        apply_admin_feedback_update(
            feedback=obj,
            actor=request.user,
            old_status=old.status,
            old_response=old.admin_response,
        )
    
class FeedbackSubmitForm(forms.Form):
    subject = forms.CharField(max_length=200, widget=forms.TextInput(attrs={"class": "vTextField"}))
    message = forms.CharField(widget=forms.Textarea(attrs={"rows": 6, "class": "vLargeTextField"}))


def submit_feedback_view(request):
    """
    A custom admin page to submit feedback.
    - Any authenticated admin user can submit.
    - Feedback entries are only viewable by superuser (via FeedbackAdmin above).
    """
    if request.method == "POST":
        form = FeedbackSubmitForm(request.POST)
        if form.is_valid():
            obj = Feedback(
                subject=form.cleaned_data["subject"],
                message=form.cleaned_data["message"],
                submitted_by=request.user,
            )

            # If association admin, auto attach their association
            assoc_admin = getattr(request.user, "association_admin", None)
            if assoc_admin:
                obj.association = assoc_admin.association

            # If you ever link Member to User later, you can set obj.member here.
            # For now we leave obj.member optional.

            obj.save()

            messages.success(request, "Thanks! Your feedback has been submitted successfully.")
            return redirect("admin:index")
    else:
        form = FeedbackSubmitForm()

    context = dict(
        admin.site.each_context(request),
        title="Submit Feedback",
        form=form,
    )
    return TemplateResponse(request, "admin/submit_feedback.html", context)


# ---- register custom URL under /admin/submit-feedback/ ----
_original_get_urls = admin.site.get_urls

def _custom_get_urls():
    urls = _original_get_urls()
    from .admin_views import (
        import_export_centre,
        import_export_export,
        import_export_preview,
        import_export_template,
        import_export_upload,
    )
    custom = [
        path(
            "import-export/",
            admin.site.admin_view(import_export_centre),
            name="import_export_centre",
        ),
        path(
            "import-export/<str:module_key>/import/",
            admin.site.admin_view(import_export_upload),
            name="import_export_upload",
        ),
        path(
            "import-export/<str:module_key>/preview/",
            admin.site.admin_view(import_export_preview),
            name="import_export_preview",
        ),
        path(
            "import-export/<str:module_key>/export/<str:file_type>/",
            admin.site.admin_view(import_export_export),
            name="import_export_export",
        ),
        path(
            "import-export/<str:module_key>/template/<str:file_type>/",
            admin.site.admin_view(import_export_template),
            name="import_export_template",
        ),
        path(
            "submit-feedback/",
            admin.site.admin_view(submit_feedback_view),
            name="submit_feedback",
        ),
    ]
    return custom + urls

admin.site.get_urls = _custom_get_urls


@admin.register(GuildCabinet)
class GuildCabinetAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    inlines = [GuildExecutiveInline]
    list_display = ("name", "year", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "year")
    ordering = ("-year",)
    fields = ("name", "year", "is_active")

    def has_module_permission(self, request):
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request) or self.is_association_admin(request)

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
    
    def get_inline_instances(self, request, obj=None):
        return super().get_inline_instances(request, obj)
    
@admin.register(GuildExecutive)
class GuildExecutiveAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    change_form_template = "admin/campus_nexus/guildexecutive/change_form.html"
    list_display = ("cabinet", "photo_thumb", "position_type", "ministry", "member", "reports_to")
    list_filter = ("cabinet", "position_type")
    search_fields = ("ministry", "member__first_name", "member__last_name", "member__registration_number")
    autocomplete_fields = ("member", "cabinet", "reports_to")
    ordering = ("-cabinet__year", "sort_order", "ministry", "member__first_name")
    fields = ("cabinet", "position_type", "ministry", "member", "reports_to", "photo", "photo_thumb")
    readonly_fields = ("photo_thumb",)

    def _can_edit(self, request):
        return request.user.is_superuser or self.is_guild_admin(request)

    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_dean(request)
            or self.is_association_admin(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self._can_edit(request)

    def has_change_permission(self, request, obj=None):
        return self._can_edit(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_readonly_fields(self, request, obj=None):
        if self._can_edit(request):
            return ["photo_thumb"]
        return [f.name for f in self.model._meta.fields] + ["photo_thumb"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("member", "cabinet", "reports_to__member")

    def photo_thumb(self, obj):
        if obj.photo:
            return format_html(
                '<img src="{}" style="width:34px;height:34px;border-radius:50%;object-fit:cover;" />',
                obj.photo.url
            )
        if obj.member and obj.member.photo:
            return format_html(
                '<img src="{}" style="width:34px;height:34px;border-radius:50%;object-fit:cover;" />',
                obj.member.photo.url
            )
        return "—"
    photo_thumb.short_description = "Photo"

@admin.register(Announcement)
class AnnouncementAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ("title", "audience", "association", "faculty", "is_published", "created_at", "posted_by")
    list_filter = ("audience", "is_published", "association", "faculty", "created_at")
    search_fields = ("title", "message")
    readonly_fields = ("created_at", "posted_by")

    fieldsets = (
        (None, {"fields": ("title", "message")}),
        ("Audience & Targeting", {"fields": ("audience", "association", "faculty", "cabinet")}),
        ("Publishing", {"fields": ("is_published",)}),
        ("Audit", {"fields": ("posted_by", "created_at")}),
    )

    def has_module_permission(self, request):
        return (
            request.user.is_superuser
            or self.is_guild_admin(request)
            or self.is_association_admin(request)
            or self.is_dean(request)  # dean can view (we'll enforce read-only below)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        # allow guild + association admins to add announcements
        return request.user.is_superuser or self.is_guild_admin(request) or self.is_association_admin(request)

    def has_change_permission(self, request, obj=None):
        # dean cannot edit anything
        if self.is_dean(request):
            return False

        # superuser/guild can edit all
        if request.user.is_superuser or self.is_guild_admin(request):
            return True

        # association admin: can only edit their own announcements
        if self.is_association_admin(request):
            if obj is None:
                return True
            return obj.posted_by_id == request.user.id

        return False

    def has_delete_permission(self, request, obj=None):
        # keep deletion only for superuser (safe)
        return request.user.is_superuser

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        # superuser sees all
        if request.user.is_superuser:
            return qs

        # guild admin sees all
        if self.is_guild_admin(request):
            return qs

        # dean: ONLY published
        if self.is_dean(request):
            return qs.filter(is_published=True)

        # association admin:
        # - sees published global
        # - sees published for their association
        # - sees their own drafts/unpublished too
        assoc_admin = self.get_association_admin(request)
        if assoc_admin:
            assoc = assoc_admin.association
            return qs.filter(
                models.Q(is_published=True, audience="all")
                | models.Q(is_published=True, audience="association", association=assoc)
                | models.Q(posted_by=request.user)
            )

        return qs.none()

    def save_model(self, request, obj, form, change):
        if not change and not obj.posted_by_id:
            obj.posted_by = request.user

        # Association admins: force audience to association + lock association
        assoc_admin = self.get_association_admin(request)
        if assoc_admin and not (request.user.is_superuser or self.is_guild_admin(request)):
            obj.audience = "association"
            obj.association = assoc_admin.association
            obj.faculty = None

        super().save_model(request, obj, form, change)

from django.utils.html import format_html

def format_currency(amount, currency="UGX"):
    if amount is None:
        return "—"
    return f"{currency} {amount:,.0f}"

@admin.register(BillableItem)
class BillableItemAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = ('name', 'association', 'amount', 'category', 'is_active', 'created_at')
    list_filter = ('association', 'category', 'is_active', 'is_recurring', 'created_at')
    search_fields = ('name', 'description', 'association__name')
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('association', 'name', 'description', 'category')
        }),
        ('Pricing', {
            'fields': ('amount',)
        }),
        ('Recurrence', {
            'fields': ('is_recurring', 'recurrence_type'),
            'description': 'Enable recurring billing for automated bill generation'
        }),
        ('Status', {
            'fields': ('is_active',)
        }),
    )
    
    readonly_fields = ('created_by', 'created_at', 'updated_at')
    
    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        if self.is_association_admin(request) and not (request.user.is_superuser or self.is_guild_admin(request)):
            obj.association = request.user.association_admin.association
        super().save_model(request, obj, form, change)
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return qs
        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin:
            return qs.filter(association=assoc_admin.association)
        return qs.none()

@admin.register(Bill)
class BillAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = (
        'title', 'association', 'status', 'total_members_billed_col',
        'total_amount_due_formatted', 'total_amount_collected_formatted',
        'total_balance_formatted', 'due_date', 'created_at'
    )
    list_filter = (
        'association', 'status', 'attachment_type',
        'created_at', 'due_date'
    )
    search_fields = ('title', 'description', 'association__name')
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('association', 'billable_item', 'description')
        }),
        ('Bill Details', {
            'fields': ('issue_date', 'due_date', 'attachment_type')
        }),
        ('Status & Control', {
            'fields': ('status',)
        }),
    )
    
    readonly_fields = (
        'created_by', 'created_at', 'updated_at',
        'issue_date'
    )
    
    actions = [
        'activate_bills',
        'cancel_bills',
        'attach_to_selective_members',
        'attach_to_all_active_members'
    ]
    
    def get_readonly_fields(self, request, obj=None):
        ro_fields = list(super().get_readonly_fields(request, obj))
        if obj and obj.status == 'active':
            ro_fields.append('association')
            ro_fields.append('billable_item')
        return tuple(ro_fields)
    
    def total_members_billed_col(self, obj):
        return getattr(obj, 'members_count', 0)
    total_members_billed_col.short_description = "Members Billed"
    
    def total_amount_due_formatted(self, obj):
        return format_currency(getattr(obj, 'total_due', 0))
    total_amount_due_formatted.short_description = "Total Amount Due"
    
    def total_amount_collected_formatted(self, obj):
        return format_currency(getattr(obj, 'total_collected', 0))
    total_amount_collected_formatted.short_description = "Total Collected"
    
    def total_balance_formatted(self, obj):
        total_due = getattr(obj, 'total_due', 0) or 0
        total_collected = getattr(obj, 'total_collected', 0) or 0
        total_waived = getattr(obj, 'total_waived', 0) or 0
        balance = total_due - total_collected - total_waived
        return format_currency(max(0, balance))
    total_balance_formatted.short_description = "Total Balance"
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        qs = qs.annotate(
            members_count=Count('memberships', filter=~Q(memberships__status='cancelled'), distinct=True),
            total_due=Sum('memberships__amount_due', filter=~Q(memberships__status='cancelled')),
            total_collected=Sum('memberships__charges__payments__amount_paid', filter=Q(memberships__charges__payments__status='recorded')),
            total_waived=Sum('memberships__amount_waived', filter=~Q(memberships__status='cancelled'))
        )
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return qs
        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin:
            return qs.filter(association=assoc_admin.association)
        return qs.none()
    
    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        if self.is_association_admin(request) and not (request.user.is_superuser or self.is_guild_admin(request)):
            obj.association = request.user.association_admin.association
        super().save_model(request, obj, form, change)
    
    @admin.action(description="Activate selected bills")
    def activate_bills(self, request, queryset):
        updated = queryset.filter(status='draft').update(status='active')
        self.message_user(request, f"{updated} bill(s) activated.")
    
    @admin.action(description="Cancel selected bills")
    def cancel_bills(self, request, queryset):
        updated = queryset.exclude(status='cancelled').update(status='cancelled')
        self.message_user(request, f"{updated} bill(s) cancelled.")
    
    @admin.action(description="Attach selected bills to specific members")
    def attach_to_selective_members(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, "Please select exactly one bill to attach to specific members.", level=messages.ERROR)
            return
        bill = queryset.first()
        return HttpResponseRedirect(f'attach-members/{bill.id}/')
    
    @admin.action(description="Attach selected bills to ALL ACTIVE members")
    def attach_to_all_active_members(self, request, queryset):
        count = 0
        for bill in queryset.filter(status='draft'):
            memberships = Membership.objects.filter(
                association=bill.association,
                status='active'
            ).exclude(
                bills__bill=bill
            )
            
            bill_memberships = [
                BillMembership(
                    bill=bill,
                    membership=membership,
                    amount_due=bill.amount
                ) for membership in memberships
            ]
            BillMembership.objects.bulk_create(bill_memberships, ignore_conflicts=True)
            count += len(bill_memberships)
            
            bill.status = 'active'
            bill.save(update_fields=['status'])
        
        from django.contrib import messages
        self.message_user(request, f"Successfully attached bills to {count} member(s).", level=messages.SUCCESS)
        
    def get_urls(self):
        urls = super().get_urls()
        from django.urls import path
        from .admin_views import attach_bill_to_members
        custom_urls = [
            path(
                'attach-members/<int:bill_id>/',
                self.admin_site.admin_view(attach_bill_to_members),
                name='campus_nexus_bill_attach_members',
            )
        ]
        return custom_urls + urls

@admin.register(BillMembership)
class BillMembershipAdmin(CheckUserIdentityMixin, admin.ModelAdmin):
    list_display = (
        'member_name', 'bill_title', 'amount_due_formatted',
        'amount_paid_formatted', 'amount_waived_formatted', 'balance_formatted', 'status',
        'paid_at'
    )
    list_filter = (
        'status', 'bill__association', 'assigned_at', 'paid_at',
        'bill__due_date'
    )
    search_fields = (
        'membership__member__first_name',
        'membership__member__last_name',
        'bill__title'
    )
    
    fieldsets = (
        ('Bill & Member', {
            'fields': ('bill', 'membership')
        }),
        ('Amount & Status', {
            'fields': (
                'amount_due', 'amount_waived', 'status',
            )
        }),
        ('Payment Timeline', {
            'fields': ('assigned_at', 'paid_at')
        }),
        ('Waiver Information', {
            'fields': ('waived_at', 'waived_by', 'waive_reason'),
            'classes': ('collapse',)
        }),
    )
    
    readonly_fields = ('assigned_at',)
    
    actions = ['waive_selected_bills', 'unwaive_bills']
    
    def member_name(self, obj):
        return obj.membership.member.full_name
    member_name.short_description = "Member"
    member_name.admin_order_field = 'membership__member__first_name'
    
    def bill_title(self, obj):
        return obj.bill.title
    bill_title.short_description = "Bill"
    bill_title.admin_order_field = 'bill__title'
    
    def amount_due_formatted(self, obj):
        return format_currency(obj.amount_due)
    amount_due_formatted.short_description = "Amount Due"
    
    def amount_paid_formatted(self, obj):
        return format_currency(getattr(obj, 'paid_total', 0))
    amount_paid_formatted.short_description = "Amount Paid"
    
    def amount_waived_formatted(self, obj):
        return format_currency(obj.amount_waived)
    amount_waived_formatted.short_description = "Amount Waived"
    
    def balance_formatted(self, obj):
        paid = getattr(obj, 'paid_total', 0) or 0
        waived = obj.amount_waived or 0
        balance = obj.amount_due - paid - waived
        return format_currency(max(0, balance))
    balance_formatted.short_description = "Balance"
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        qs = qs.annotate(
            paid_total=Sum('charges__payments__amount_paid', filter=Q(charges__payments__status='recorded'))
        )
        if request.user.is_superuser or self.is_guild_admin(request) or self.is_dean(request):
            return qs
        assoc_admin = getattr(request.user, "association_admin", None)
        if assoc_admin:
            return qs.filter(bill__association=assoc_admin.association)
        return qs.none()
    
    @admin.action(description="Waive selected member bills")
    def waive_selected_bills(self, request, queryset):
        if queryset.count() != 1:
            from django.contrib import messages
            self.message_user(request, "Please select exactly one bill to waive at a time.", level=messages.ERROR)
            return
        bm = queryset.first()
        return HttpResponseRedirect(f'{bm.id}/waive/')
    
    @admin.action(description="Unwaive (mark as unpaid/partial)")
    def unwaive_bills(self, request, queryset):
        for bm in queryset.filter(status='waived'):
            bm.amount_waived = 0
            bm.status = 'unpaid'
            bm.waived_at = None
            bm.waived_by = None
            bm.waive_reason = ''
            bm.save()
            bm.update_status_from_payments()
        from django.contrib import messages
        self.message_user(request, "Selected bills unwaived and status recalculated.", level=messages.SUCCESS)

    def get_urls(self):
        urls = super().get_urls()
        from django.urls import path
        from .admin_views import waive_bill_membership
        custom_urls = [
            path(
                '<int:billmembership_id>/waive/',
                self.admin_site.admin_view(waive_bill_membership),
                name='campus_nexus_billmembership_waive',
            )
        ]
        return custom_urls + urls


# ---------------------------------------------------------------------
# Role switches (must stay last, so every admin class above is covered)
# ---------------------------------------------------------------------
from .services.role_switches import enforce as enforce_role_switches

enforce_role_switches()
