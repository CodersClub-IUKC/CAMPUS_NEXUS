import hashlib
import secrets
import uuid

from django.db import models
from django.utils import timezone
from django.core.validators import RegexValidator
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.core.files.base import ContentFile
from django.conf import settings
from django.core.files.storage import default_storage
from .countries import COUNTRY_CHOICES
try:
    from .theme_utils import get_association_theme_data
except Exception:
    def get_association_theme_data(association):

        name = getattr(association, "name", "association")
        # Minimal default CSS; adjust as needed.
        return {
            "primary_color": "",
            "secondary_color": "",
            "css": "/* default theme for {} */\n:root {{ --association-name: \"{}\"; }}\n".format(name, name),
        }


User = get_user_model()


class Faculty(models.Model):
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
      verbose_name_plural = 'Faculties'

    def __str__(self):
        return self.name

class Dean(models.Model):
    """
    Represents the Dean of Students (read-only stakeholder role).

    We keep this as a OneToOne model to the Django user so that:
    - authentication stays in Django admin,
    - authorization is determined by the presence of user.dean,
    - we avoid relying on fragile username/group checks.
    """
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="dean",
        limit_choices_to={"is_staff": True, "is_superuser": False},
    )

    def clean(self):
        if self.user and self.user.is_superuser:
            raise ValidationError("Superusers cannot be assigned as Deans.")
        if self.user and not self.user.is_staff:
            raise ValidationError("Deans must have is_staff=True to access the admin site.")

    def __str__(self):
        return f"{self.user.username}"

class Guild(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='guild', limit_choices_to={'is_staff': True, 'is_superuser': False})

    def clean(self):
        if self.user and self.user.is_superuser:
            raise ValidationError("Superusers cannot be assigned as Guilds.")

        # Require staff=True so they can log in to admin
        if self.user and not self.user.is_staff:
            raise ValidationError("Guilds must have is_staff=True to access the admin site.")

    def __str__(self):
        return f"{self.user.username}"


class Course(models.Model):
    name = models.CharField(max_length=100)
    faculty = models.ForeignKey(Faculty, on_delete=models.CASCADE, related_name='courses')
    duration_years = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

class AssociationAdmin(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='association_admin', limit_choices_to={'is_staff': True, 'is_superuser': False})
    association = models.ForeignKey('Association', on_delete=models.CASCADE, related_name='admins')
    profile_photo = models.ImageField(upload_to="associations/presidents/", blank=True, null=True)
    title = models.CharField(max_length=80, blank=True, default="Association Admin")
    bio = models.TextField(blank=True, default="")

    def clean(self):
        if self.user and self.user.is_superuser:
            raise ValidationError("Superusers cannot be assigned as Association Admins.")

        # Require staff=True so they can log in to admin
        if self.user and not self.user.is_staff:
            raise ValidationError("Association Admins must have is_staff=True to access the admin site.")

    def __str__(self):
        return f"{self.user.username} - {self.association.name}"


class Association(models.Model):
    name = models.CharField(max_length=100)
    faculty = models.ForeignKey(Faculty, on_delete=models.SET_NULL, null=True, blank=True, related_name='associations')
    description = models.TextField(blank=True)
    logo_image = models.ImageField(upload_to='associations/logos/', blank=True, null=True)
    theme_css_file = models.FileField(upload_to="associations/themes/", blank=True, null=True, editable=False)
    theme_primary_color = models.CharField(max_length=7, blank=True, default="", editable=False)
    theme_secondary_color = models.CharField(max_length=7, blank=True, default="", editable=False)
    theme_version = models.CharField(max_length=12, blank=True, default="", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)


    def save(self, *args, **kwargs):
        # Detect logo change BEFORE saving
        logo_changed = False
        if self.pk:
            old = Association.objects.filter(pk=self.pk).only("logo_image").first()
            if old:
                logo_changed = old.logo_image != self.logo_image
        else:
            logo_changed = bool(self.logo_image)

        # First save normally
        super().save(*args, **kwargs)

        # If logo changed, generate association-specific CSS WITHOUT triggering model save again.
        if logo_changed and self.logo_image:
            theme_data = get_association_theme_data(self)
            css_content = theme_data.get("css") if isinstance(theme_data, dict) else None

            if isinstance(css_content, str) and css_content.strip():
                css_hash = hashlib.sha256(css_content.encode("utf-8")).hexdigest()[:12]
                file_name = f"association_{self.id}_{css_hash}.css"

                # Remove prior theme file to avoid orphaned versions
                if self.theme_css_file and self.theme_css_file.name:
                    try:
                        default_storage.delete(self.theme_css_file.name)
                    except Exception:
                        pass

                # Save file via storage without triggering model save
                self.theme_css_file.save(
                    file_name,
                    ContentFile(css_content.encode("utf-8")),
                    save=False,
                )

                # Keep this instance in step, so saving it again does not blank the colours.
                self.theme_primary_color = theme_data.get("primary_color", "")
                self.theme_secondary_color = theme_data.get("secondary_color", "")
                self.theme_version = css_hash

                # Update DB directly without recursion
                Association.objects.filter(pk=self.pk).update(
                    theme_css_file=self.theme_css_file.name,
                    theme_primary_color=theme_data.get("primary_color", ""),
                    theme_secondary_color=theme_data.get("secondary_color", ""),
                    theme_version=css_hash,
                )
        elif logo_changed:
            if self.theme_css_file and self.theme_css_file.name:
                try:
                    default_storage.delete(self.theme_css_file.name)
                except Exception:
                    pass

            Association.objects.filter(pk=self.pk).update(
                theme_css_file="",
                theme_primary_color="",
                theme_secondary_color="",
                theme_version="",
            )


    def __str__(self):
        return self.name


class AssociationPaymentInstruction(models.Model):
    METHOD_CHOICES = [
        ("cash", "Cash"),
    ]

    association = models.ForeignKey(
        Association,
        on_delete=models.CASCADE,
        related_name="payment_instructions",
    )
    payment_method = models.CharField(max_length=20, choices=METHOD_CHOICES, default="cash")
    payment_location = models.CharField(max_length=200)
    pay_to = models.CharField(max_length=150)
    contact_phone = models.CharField(
        max_length=20,
        blank=True,
        default="",
        validators=[RegexValidator(r'^\+?\d{9,15}$')],
    )
    instructions = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("association__name", "payment_method", "-is_active", "-updated_at")
        indexes = [
            models.Index(fields=["association", "payment_method", "is_active"]),
        ]

    def clean(self):
        super().clean()
        if self.is_active and self.association_id and self.payment_method:
            duplicate = AssociationPaymentInstruction.objects.filter(
                association_id=self.association_id,
                payment_method=self.payment_method,
                is_active=True,
            ).exclude(pk=self.pk)
            if duplicate.exists():
                raise ValidationError(
                    {
                        "is_active": (
                            "Only one active payment instruction is allowed per "
                            "association and payment method."
                        )
                    }
                )

    def __str__(self):
        return f"{self.association.name} - {self.get_payment_method_display()}"

class Member(models.Model):
    MEMBER_TYPES = [
        ('student', 'Student'),
        ('alumni', 'Alumni'),
        ('external', 'External'),
    ]

    first_name = models.CharField(max_length=50, default='')
    last_name = models.CharField(max_length=50, default='')
    user = models.OneToOneField(
        User,
        on_delete=models.SET_NULL,
        related_name="member_profile",
        null=True,
        blank=True,
    )
    photo = models.ImageField(upload_to="members/photos/", blank=True, null=True)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=15, validators=[RegexValidator(r'^\+?\d{9,15}$')])

    registration_number = models.CharField(max_length=20, unique=True, null=True, blank=True, db_index=True)
    national_id_number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_members')
    created_in_association = models.ForeignKey(Association, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_members')
    nationality = models.CharField(max_length=100, choices=COUNTRY_CHOICES, blank=True)
    member_type = models.CharField(max_length=10, choices=MEMBER_TYPES)
    faculty = models.ForeignKey(Faculty, on_delete=models.SET_NULL, null=True, blank=True)
    course = models.ForeignKey(Course, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    def clean(self):
        if self.member_type in ['student', 'alumni'] and not self.registration_number:
            raise ValidationError("Registration number is required for students and alumni.")
        if self.member_type == 'external' and not self.national_id_number:
            raise ValidationError("National ID number (NIN) is required for external members.")

    def __str__(self):
        return f"{self.full_name} ({self.registration_number})"

class Membership(models.Model):
    STATUS_CHOICES = [
        ("active", "Active"),
        ("inactive", "Inactive"),
        ("suspended", "Suspended"),
    ]

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="memberships")
    association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name="memberships")
    joined_at = models.DateTimeField(auto_now_add=True)
    verification_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)

    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="active")

    subscription_anchor_date = models.DateField(
        null=True,
        blank=True,
        help_text="Start date used to calculate subscription cycles. Leave blank to use today.",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["member", "association"],
                name="unique_member_per_association",
                violation_error_message=(
                    "This member is already registered in this association. "
                    "Use the existing membership record instead of creating a duplicate."
                ),
            )
        ]

    def clean(self):
        super().clean()

        if not self.association_id:
            raise ValidationError({"association": "Association is required."})
        if not self.member_id:
            # Let field-level validation handle required member errors.
            return

        # Auto default anchor date on create (keeps your logic consistent)
        if not self.pk and not self.subscription_anchor_date:
            self.subscription_anchor_date = timezone.localdate()

        assoc = self.association
        if not assoc.faculty_id:
            return

        existing = (
            Membership.objects.filter(member_id=self.member_id, association__faculty__isnull=False)
            .exclude(pk=self.pk)
            .select_related("association__faculty")
            .first()
        )
        if existing:
            raise ValidationError(
                {
                    NON_FIELD_ERRORS: (
                        "Member you are trying to add already belongs to an academic association "
                        f"({existing.association.name} - {existing.association.faculty.name}). "
                        "A member can belong to only one academic association."
                    )
                }
            )

    def save(self, *args, **kwargs):
        if not self.subscription_anchor_date:
            self.subscription_anchor_date = timezone.localdate()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.member.full_name} → {self.association.name}"


class MembershipApplication(models.Model):
    STATUS_PENDING_APPROVAL = "pending_approval"
    STATUS_APPROVED_PENDING_PAYMENT = "approved_pending_payment"
    STATUS_ACTIVE = "active"
    STATUS_REJECTED = "rejected"
    STATUS_CANCELLED = "cancelled"

    OPEN_STATUSES = (
        STATUS_PENDING_APPROVAL,
        STATUS_APPROVED_PENDING_PAYMENT,
    )

    STATUS_CHOICES = [
        (STATUS_PENDING_APPROVAL, "Pending Approval"),
        (STATUS_APPROVED_PENDING_PAYMENT, "Approved - Pending Payment"),
        (STATUS_ACTIVE, "Active"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="membership_applications")
    association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name="membership_applications")
    membership = models.OneToOneField(
        Membership,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="application",
    )
    charge = models.OneToOneField(
        "Charge",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="membership_application",
    )
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_PENDING_APPROVAL)
    applied_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_membership_applications",
    )
    rejection_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-applied_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["member", "association"],
                condition=Q(status__in=["pending_approval", "approved_pending_payment"]),
                name="unique_open_membership_application",
            )
        ]
        indexes = [
            models.Index(fields=["member", "status"]),
            models.Index(fields=["association", "status"]),
            models.Index(fields=["applied_at"]),
        ]

    @property
    def is_open(self):
        return self.status in self.OPEN_STATUSES

    def __str__(self):
        return f"{self.member.full_name} → {self.association.name} ({self.get_status_display()})"

class Cabinet(models.Model):
   association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name='cabinets')
   year = models.CharField(max_length=10)

   def __str__(self):
       return f"{self.association.name} Cabinet ({self.year})"

class CabinetMember(models.Model):
    cabinet = models.ForeignKey(Cabinet, on_delete=models.CASCADE, related_name='cabinet_members')
    member = models.ForeignKey(Member, on_delete=models.CASCADE)
    role = models.CharField(max_length=50)

    class Meta:
        unique_together = ('cabinet', 'role')

    def __str__(self):
        return f"{self.role} - {self.member.full_name}"

class Fee(models.Model):
    FEE_TYPE_CHOICES = [
        ('membership', 'Membership'),
        ('subscription', 'Subscription'),
    ]

    association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name='fees')
    fee_type = models.CharField(max_length=20, choices=FEE_TYPE_CHOICES)

    amount = models.DecimalField(max_digits=10, decimal_places=2)
    duration_months = models.PositiveIntegerField(default=0)

    # enforcement per association policy
    grace_days = models.PositiveIntegerField(default=0)
    reminder_days_before_due = models.JSONField(default=list, blank=True)  # e.g. [14, 3]
    max_missed_cycles = models.PositiveIntegerField(default=2)
    created_at = models.DateTimeField(auto_now_add=True)
    allow_installments = models.BooleanField(default=True)

    def save(self, *args, **kwargs):
        # Only apply defaults when the field hasn't been explicitly set,
        # so admin-configured values are preserved on subsequent saves.
        if not self.reminder_days_before_due:
            if self.fee_type == "subscription":
                self.reminder_days_before_due = [3]
            else:
                self.reminder_days_before_due = []
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.association.name} - {self.get_fee_type_display()} Fee - {self.amount}"


class Charge(models.Model):
    PURPOSE_CHOICES = [
        ("membership_fee", "Membership Fee"),
        ("subscription_fee", "Subscription Fee"),
        ("event", "Event / Dinner"),
        ("merch", "Merchandise"),
        ("donation", "Donation"),
        ("other", "Other"),
    ]

    STATUS_CHOICES = [
        ("unpaid", "Unpaid"),
        ("partial", "Partial"),
        ("paid", "Paid"),
        ("cancelled", "Cancelled"),
    ]

    association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name="charges")
    membership = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="charges")

    # Optional link to your Fee (for dues)
    fee = models.ForeignKey(Fee, on_delete=models.SET_NULL, null=True, blank=True, related_name="charges")
    
    bill_membership = models.ForeignKey(
        'BillMembership',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='charges',
        help_text="Link to bill membership (new billing system)"
    )

    purpose = models.CharField(max_length=30, choices=PURPOSE_CHOICES, default="other")
    title = models.CharField(max_length=200, blank=True, default="")
    description = models.TextField(blank=True, default="")

    amount_due = models.DecimalField(max_digits=12, decimal_places=2)
    due_date = models.DateField(null=True, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="unpaid")

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_charges")
    created_at = models.DateTimeField(auto_now_add=True)

    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    is_overdue = models.BooleanField(default=False)

    @property
    def balance(self):
        paid = self.amount_paid_total
        remaining = self.amount_due - paid
        return remaining if remaining > 0 else 0

    def clean(self):
        # Ensure membership matches association
        if self.membership_id and self.association_id:
            if self.membership.association_id != self.association_id:
                raise ValidationError({"membership": "Membership must belong to the selected association."})

        # Fee must belong to the same association
        if self.fee_id and self.association_id:
            if self.fee.association_id != self.association_id:
                raise ValidationError({"fee": "Fee must belong to the selected association."})

        if self.amount_due is not None and self.amount_due <= 0:
            raise ValidationError({"amount_due": "Amount due must be greater than 0."})

    @property
    def amount_paid_total(self):
        return (
            self.payments.filter(status="recorded")
            .aggregate(s=models.Sum("amount_paid"))
            .get("s")
            or 0
        )

    def recompute_status(self):
        if self.status == "cancelled":
            return
        paid = self.amount_paid_total
        if paid <= 0:
            self.status = "unpaid"
        elif paid < self.amount_due:
            self.status = "partial"
        else:
            self.status = "paid"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["membership", "fee", "period_start", "period_end"],
                name="uniq_charge_per_cycle",
            )
        ]

    def __str__(self):
        label = self.title or self.get_purpose_display()
        return f"{self.membership.member.full_name} • {label} • {self.amount_due}"
class Payment(models.Model):
    STATUS_CHOICES = [
        ("recorded", "Recorded"),
        ("reversed", "Reversed"),
    ]

    METHOD_CHOICES = [
        ("cash", "Cash"),
        ("momo", "Mobile Money"),
        ("bank", "Bank"),
        ("other", "Other"),
    ]

    charge = models.ForeignKey(Charge, on_delete=models.CASCADE, related_name="payments", null=True, blank=True)
    membership = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="payments")

    # Optional: keep fee for backward compatibility / reporting
    fee = models.ForeignKey(Fee, on_delete=models.SET_NULL, null=True, blank=True, related_name="payments")

    amount_paid = models.DecimalField(max_digits=12, decimal_places=2)
    paid_at = models.DateTimeField(default=timezone.now)   # when member paid
    recorded_at = models.DateTimeField(auto_now_add=True)  # when treasurer recorded
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="recorded_payments")

    payment_method = models.CharField(max_length=20, choices=METHOD_CHOICES, default="cash")
    reference_code = models.CharField(max_length=120, blank=True, default="", db_index=True)
    receipt_image = models.ImageField(upload_to="payments/receipts/", null=True, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="recorded")
    note = models.TextField(blank=True, default="")

    def clean(self):
        super().clean()

        # Ensure membership belongs to charge association and matches charge membership
        if self.charge_id:
            if self.membership_id and self.charge.membership_id != self.membership_id:
                raise ValidationError({"membership": "Membership must match the charge membership."})

            if self.membership_id and self.membership.association_id != self.charge.association_id:
                raise ValidationError({"membership": "Membership must belong to the same association as the charge."})

            # Fee sanity
            if self.fee_id and self.charge.fee_id and self.fee_id != self.charge.fee_id:
                raise ValidationError({"fee": "Fee must match the charge fee."})

        if self.amount_paid is not None and self.amount_paid <= 0:
            raise ValidationError({"amount_paid": "Amount paid must be greater than 0."})

        if self.charge_id and self.status == "recorded":
            if self.charge.status == "cancelled":
                raise ValidationError({"charge": "Cancelled charges cannot receive payments."})

            paid_queryset = self.charge.payments.filter(status="recorded")
            if self.pk:
                paid_queryset = paid_queryset.exclude(pk=self.pk)
            already_paid = paid_queryset.aggregate(total=models.Sum("amount_paid")).get("total") or 0
            outstanding = self.charge.amount_due - already_paid
            if self.amount_paid is not None and self.amount_paid > outstanding:
                raise ValidationError(
                    {
                        "amount_paid": (
                            "Payment amount exceeds the outstanding charge balance "
                            f"of UGX {outstanding}."
                        )
                    }
                )

        if self.reference_code:
            existing = Payment.objects.filter(reference_code__iexact=self.reference_code).exclude(pk=self.pk)
            if existing.exists():
                raise ValidationError({"reference_code": "Payment reference code must be unique."})

        if self.pk:
            old_reference = Payment.objects.filter(pk=self.pk).values_list("reference_code", flat=True).first()
            if old_reference and self.reference_code != old_reference:
                raise ValidationError({"reference_code": "Payment reference code cannot be changed."})

    @classmethod
    def generate_reference_code(cls):
        year = timezone.now().year
        for _attempt in range(20):
            reference_code = f"PAY-{year}-{secrets.token_hex(4).upper()}"
            if not cls.objects.filter(reference_code__iexact=reference_code).exists():
                return reference_code
        raise ValidationError({"reference_code": "Could not generate a unique payment reference code."})

    def save(self, *args, **kwargs):
        if not self.reference_code:
            self.reference_code = self.generate_reference_code()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.membership.member.full_name} - {self.amount_paid}"


class Expense(models.Model):
    CATEGORY_CHOICES = [
        ("operations", "Operations"),
        ("event", "Event"),
        ("logistics", "Logistics"),
        ("welfare", "Welfare"),
        ("marketing", "Marketing"),
        ("other", "Other"),
    ]

    METHOD_CHOICES = [
        ("cash", "Cash"),
        ("momo", "Mobile Money"),
        ("bank", "Bank"),
        ("other", "Other"),
    ]

    STATUS_CHOICES = [
        ("recorded", "Recorded"),
        ("reversed", "Reversed"),
    ]

    association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name="expenses")
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="other")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    spent_at = models.DateTimeField(default=timezone.now)
    recorded_at = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_expenses",
    )
    approved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_expenses",
    )
    payment_method = models.CharField(max_length=20, choices=METHOD_CHOICES, default="cash")
    payee = models.CharField(max_length=150, blank=True, default="")
    reference_code = models.CharField(max_length=120, blank=True, default="")
    receipt_image = models.ImageField(upload_to="expenses/receipts/", null=True, blank=True)
    description = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="recorded")

    class Meta:
        ordering = ("-spent_at", "-recorded_at")
        indexes = [
            models.Index(fields=["association", "spent_at"]),
            models.Index(fields=["status"]),
            models.Index(fields=["category"]),
        ]

    def clean(self):
        super().clean()
        if self.amount is not None and self.amount <= 0:
            raise ValidationError({"amount": "Amount must be greater than 0."})

    def __str__(self):
        return f"{self.association.name} - {self.title} ({self.amount})"


class PaymentReminderLog(models.Model):
    REMINDER_TYPES = [
        ("before_due", "Before Due"),
        ("overdue", "Overdue"),
        ("final_warning", "Final Warning"),
    ]

    membership = models.ForeignKey(
        "campus_nexus.Membership",
        on_delete=models.CASCADE,
        related_name="reminder_logs",
    )
    charge = models.ForeignKey(
        "campus_nexus.Charge",
        on_delete=models.CASCADE,
        related_name="reminder_logs",
    )

    reminder_type = models.CharField(max_length=30, choices=REMINDER_TYPES)
    scheduled_for = models.DateField()
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["charge", "reminder_type", "scheduled_for"],
                name="unique_reminder_per_charge_per_day",
            )
        ]

    def __str__(self):
        return f"{self.membership} | {self.charge} | {self.reminder_type} @ {self.scheduled_for}"


class AuditLog(models.Model):
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    association = models.ForeignKey(
        "Association",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=64)
    model_name = models.CharField(max_length=120)
    object_id = models.CharField(max_length=64, blank=True, default="")
    object_repr = models.CharField(max_length=255, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["created_at"]),
            models.Index(fields=["action"]),
            models.Index(fields=["model_name"]),
            models.Index(fields=["association", "created_at"]),
        ]

    def __str__(self):
        return f"{self.created_at} | {self.action} | {self.model_name}#{self.object_id}"


class Notification(models.Model):
    TYPE_ACCOUNT = "account"
    TYPE_MEMBERSHIP = "membership"
    TYPE_APPLICATION = "application"
    TYPE_PAYMENT = "payment"
    TYPE_EVENT = "event"
    TYPE_ANNOUNCEMENT = "announcement"
    TYPE_SYSTEM = "system"

    TYPE_CHOICES = [
        (TYPE_ACCOUNT, "Account"),
        (TYPE_MEMBERSHIP, "Membership"),
        (TYPE_APPLICATION, "Application"),
        (TYPE_PAYMENT, "Payment"),
        (TYPE_EVENT, "Event"),
        (TYPE_ANNOUNCEMENT, "Announcement"),
        (TYPE_SYSTEM, "System"),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="member_notifications",
    )
    title = models.CharField(max_length=160)
    message = models.TextField()
    notification_type = models.CharField(max_length=24, choices=TYPE_CHOICES, default=TYPE_SYSTEM)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    related_url = models.CharField(max_length=255, blank=True, default="")
    related_object_type = models.CharField(max_length=120, blank=True, default="")
    related_object_id = models.CharField(max_length=64, blank=True, default="")
    deduplication_key = models.CharField(max_length=180, null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["recipient", "is_read"]),
            models.Index(fields=["recipient", "created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "deduplication_key"],
                name="unique_notification_dedup_per_recipient",
            )
        ]

    def clean(self):
        super().clean()
        if self.related_url and (not self.related_url.startswith("/") or self.related_url.startswith("//")):
            raise ValidationError({"related_url": "Related URL must be a relative Member Portal path."})

    def __str__(self):
        return f"{self.recipient} - {self.title}"


class MemberNotificationPreference(models.Model):
    member = models.OneToOneField(
        Member,
        on_delete=models.CASCADE,
        related_name="notification_preferences",
    )
    event_notifications = models.BooleanField(default=True)
    announcement_notifications = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("member__first_name", "member__last_name", "member_id")

    def __str__(self):
        return f"Notification preferences for {self.member.full_name}"


class Event(models.Model):
    association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name='events')
    title = models.CharField(max_length=200)
    description = models.TextField()
    event_date = models.DateTimeField()
    venue = models.CharField(max_length=150)
    poster = models.ImageField(
        upload_to="events/posters/", blank=True, null=True,
        help_text="Optional. A JPG or PNG up to 15 MB. Members see it in their portal.",
    )
    posted_by = models.ForeignKey(Membership, on_delete=models.SET_NULL, null=True, related_name='posted_events')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class EventRegistration(models.Model):
    STATUS_REGISTERED = "registered"
    STATUS_CANCELLED = "cancelled"

    STATUS_CHOICES = [
        (STATUS_REGISTERED, "Registered"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="registrations")
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="event_registrations")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_REGISTERED)
    registered_at = models.DateTimeField(default=timezone.now)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    transition_version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-registered_at", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=["event", "member"],
                name="unique_event_registration_per_member",
            )
        ]
        indexes = [
            models.Index(fields=["member", "status"]),
            models.Index(fields=["event", "status"]),
            models.Index(fields=["registered_at"]),
        ]

    def __str__(self):
        return f"{self.member.full_name} - {self.event.title} ({self.get_status_display()})"

class Feedback(models.Model):
    CATEGORY_GENERAL = "general"
    CATEGORY_MEMBERSHIP = "membership"
    CATEGORY_PAYMENT = "payment"
    CATEGORY_EVENT = "event"
    CATEGORY_TECHNICAL = "technical"
    CATEGORY_COMPLAINT = "complaint"
    CATEGORY_SUGGESTION = "suggestion"

    CATEGORY_CHOICES = [
        (CATEGORY_GENERAL, "General"),
        (CATEGORY_MEMBERSHIP, "Membership"),
        (CATEGORY_PAYMENT, "Payment"),
        (CATEGORY_EVENT, "Event"),
        (CATEGORY_TECHNICAL, "Technical"),
        (CATEGORY_COMPLAINT, "Complaint"),
        (CATEGORY_SUGGESTION, "Suggestion"),
    ]

    STATUS_OPEN = "open"
    STATUS_IN_REVIEW = "in_review"
    STATUS_RESOLVED = "resolved"
    STATUS_CLOSED = "closed"

    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_IN_REVIEW, "In Review"),
        (STATUS_RESOLVED, "Resolved"),
        (STATUS_CLOSED, "Closed"),
    ]

    association = models.ForeignKey(
        Association, on_delete=models.SET_NULL, null=True, blank=True, related_name="feedbacks"
    )
    member = models.ForeignKey(
        Member, on_delete=models.SET_NULL, null=True, blank=True, related_name="feedbacks"
    )

    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default=CATEGORY_GENERAL)
    subject = models.CharField(max_length=200)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    admin_response = models.TextField(blank=True, default="")
    responded_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="responded_feedbacks",
    )
    responded_at = models.DateTimeField(null=True, blank=True)

    submitted_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="submitted_feedbacks"
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-submitted_at",)

    def clean(self):
        super().clean()
        if not (self.subject or "").strip():
            raise ValidationError({"subject": "Subject is required."})
        if not (self.message or "").strip():
            raise ValidationError({"message": "Message is required."})
        self.subject = self.subject.strip()
        self.message = self.message.strip()
        self.admin_response = (self.admin_response or "").strip()

    def __str__(self):
        who = self.member.full_name if self.member else (self.submitted_by.username if self.submitted_by else "Unknown")
        return f"Feedback from {who} - {self.subject}"


class GuildCabinet(models.Model):
    name = models.CharField(max_length=120, default="Guild Cabinet")
    year = models.CharField(max_length=10)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-year",)

    def __str__(self):
        return f"{self.name} ({self.year})"


class GuildExecutive(models.Model):
    POSITION_CHOICES = [
        ("guild_president", "Guild President"),
        ("lady_vice", "Lady Vice President"),
        ("vice_lady_vice", "Vice Lady Vice President"),
        ("prime_minister", "Prime Minister"),
        ("minister", "Minister"),
        ("state_minister", "State Minister (Deputy)"),
    ]

    cabinet = models.ForeignKey(GuildCabinet, on_delete=models.CASCADE, related_name="executives")
    member = models.ForeignKey("Member", on_delete=models.CASCADE, related_name="guild_executive_roles")

    position_type = models.CharField(max_length=30, choices=POSITION_CHOICES)

    # Ministers / State Ministers
    ministry = models.CharField(max_length=120, blank=True, default="")

    # State minister reports to a minister
    reports_to = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deputies",
        limit_choices_to={"position_type": "minister"},
    )

    # Photo only for executives
    photo = models.ImageField(upload_to="guild/executives/", blank=True, null=True)

    # stable ordering everywhere
    sort_order = models.PositiveIntegerField(default=1000, db_index=True)

    appointed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("sort_order", "ministry", "member__first_name")

    def clean(self):
        # Ministry required for ministers and deputies
        if self.position_type in ["minister", "state_minister"] and not self.ministry:
            raise ValidationError({"ministry": "Ministry is required for Ministers and State Ministers."})

        if self.position_type not in ["minister", "state_minister"] and self.ministry:
            raise ValidationError({"ministry": "Only Ministers/State Ministers can have a ministry."})

        # Deputy must have reports_to
        if self.position_type == "state_minister" and not self.reports_to_id:
            raise ValidationError({"reports_to": "State Minister must be assigned to a Minister (reports_to)."})

        if self.position_type != "state_minister" and self.reports_to_id:
            raise ValidationError({"reports_to": "Only State Ministers can have reports_to."})

        # Ensure reports_to is in same cabinet
        if self.position_type == "state_minister" and self.reports_to_id:
            if self.reports_to.cabinet_id != self.cabinet_id:
                raise ValidationError({"reports_to": "reports_to must be a Minister in the same cabinet year."})

    def save(self, *args, **kwargs):
        ranks = {
            "guild_president": 10,
            "lady_vice": 20,
            "vice_lady_vice": 30,
            "prime_minister": 40,
            "minister": 100,
            "state_minister": 200,
        }
        self.sort_order = ranks.get(self.position_type, 1000)
        super().save(*args, **kwargs)

    def __str__(self):
        if self.position_type in ["minister", "state_minister"]:
            return f"{self.get_position_type_display()} of {self.ministry} - {self.member.full_name}"
        return f"{self.get_position_type_display()} - {self.member.full_name}"

class Announcement(models.Model):
    AUDIENCE_CHOICES = [
        ("all", "Everyone"),
        ("association", "Specific Association"),
        ("faculty", "Specific Faculty"),
        ("guild", "Guild-wide"),
    ]

    title = models.CharField(max_length=200)
    message = models.TextField()

    audience = models.CharField(max_length=20, choices=AUDIENCE_CHOICES, default="all")

    # Optional targeting
    association = models.ForeignKey(
        "Association",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="announcements",
    )
    faculty = models.ForeignKey(
        "Faculty",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="announcements",
    )
    cabinet = models.ForeignKey(
        "GuildCabinet",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="announcements",
    )
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # Track who posted (any staff user)
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posted_announcements",
    )

    class Meta:
        ordering = ("-created_at",)

    def clean(self):
        super().clean()

        # enforce targeting consistency
        if self.audience == "association" and not self.association_id:
            raise ValidationError({"association": "Select an association for this audience."})

        if self.audience == "faculty" and not self.faculty_id:
            raise ValidationError({"faculty": "Select a faculty for this audience."})

        # prevent accidental conflicts
        if self.audience == "association":
            self.faculty = None
        if self.audience == "faculty":
            self.association = None

    def __str__(self):
        return self.title

class BillableItem(models.Model):
    CATEGORY_CHOICES = [
        ('membership_fee', 'Membership Fee'),
        ('event', 'Event Fee'),
        ('merchandise', 'Merchandise'),
        ('donation', 'Donation'),
        ('other', 'Other'),
    ]
    
    association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name='billable_items')
    name = models.CharField(max_length=200, help_text="e.g., Annual Membership, Gala Ticket")
    description = models.TextField(blank=True, help_text="Detailed description of this billable item")
    amount = models.DecimalField(max_digits=12, decimal_places=2, help_text="Amount per member in UGX")
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default='other')
    
    # Recurrence settings
    is_recurring = models.BooleanField(default=False, help_text="Create recurring bills from this item")
    recurrence_type = models.CharField(
        max_length=20,
        choices=[
            ('one_time', 'One-Time'),
            ('monthly', 'Monthly'),
            ('yearly', 'Yearly'),
        ],
        null=True,
        blank=True
    )
    
    # Status
    is_active = models.BooleanField(default=True, help_text="Inactive items won't appear in dropdowns")
    
    # Metadata
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-created_at']
        unique_together = ('association', 'name')
        verbose_name = "Billable Item"
        verbose_name_plural = "Billable Items"
    
    def __str__(self):
        return f"[{self.association.name}] {self.name} - UGX {self.amount:,.0f}"

class Bill(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('active', 'Active'),
        ('cancelled', 'Cancelled'),
    ]
    
    ATTACHMENT_TYPE_CHOICES = [
        ('selective', 'Selective Members'),
        ('all_active', 'All Active Members'),
    ]
    
    association = models.ForeignKey(Association, on_delete=models.CASCADE, related_name='bills')
    billable_item = models.ForeignKey(
        BillableItem,
        on_delete=models.PROTECT,
        related_name='bills',
        help_text="Template used to create this bill"
    )
    
    # Bill details
    title = models.CharField(
        max_length=200,
        blank=True,
        help_text="Override billable item name if needed. Leave blank to auto-fill."
    )
    description = models.TextField(blank=True, help_text="Additional details or terms")
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Amount per member. Leave blank to auto-fill from billable item."
    )
    
    # Timeline
    issue_date = models.DateField(auto_now_add=True, help_text="Date bill was created")
    due_date = models.DateField(null=True, blank=True, help_text="Payment deadline")
    
    # Attachment settings
    attachment_type = models.CharField(
        max_length=20,
        choices=ATTACHMENT_TYPE_CHOICES,
        default='selective',
        help_text="Choose how to attach this bill to members"
    )
    
    # Status
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    
    # Metadata
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_bills'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = "Bill"
        verbose_name_plural = "Bills"
    
    def __str__(self):
        return f"[{self.association.name}] {self.title} - {self.get_status_display()}"
        
    def clean(self):
        super().clean()
        if self.billable_item_id:
            if not self.title:
                self.title = self.billable_item.name
            if self.amount is None:
                self.amount = self.billable_item.amount

    def save(self, *args, **kwargs):
        if self.billable_item_id:
            if not self.title:
                self.title = self.billable_item.name
            if self.amount is None:
                self.amount = self.billable_item.amount
        super().save(*args, **kwargs)

    @property
    def total_members_billed(self):
        return self.memberships.exclude(status='cancelled').count()

    @property
    def total_amount_due(self):
        return self.memberships.exclude(status='cancelled').aggregate(
            total=models.Sum('amount_due')
        )['total'] or 0

    @property
    def total_amount_collected(self):
        return self.memberships.aggregate(
            total=models.Sum(
                'charges__payments__amount_paid',
                filter=models.Q(charges__payments__status='recorded'),
            )
        )['total'] or 0

    @property
    def total_balance(self):
        return self.total_amount_due - self.total_amount_collected

class BillMembership(models.Model):
    STATUS_CHOICES = [
        ('unpaid', 'Unpaid'),
        ('partial', 'Partial Payment'),
        ('paid', 'Paid'),
        ('waived', 'Waived'),
        ('cancelled', 'Cancelled'),
    ]
    
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name='memberships')
    membership = models.ForeignKey(
        Membership,
        on_delete=models.CASCADE,
        related_name='bills',
        help_text="Association member this bill is attached to"
    )
    
    # Amount tracking
    amount_due = models.DecimalField(max_digits=12, decimal_places=2)
    amount_waived = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='unpaid')
    
    # Timeline
    assigned_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    waived_at = models.DateTimeField(null=True, blank=True)
    
    # Waiver info
    waived_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='waived_bills'
    )
    waive_reason = models.TextField(blank=True, help_text="Why was this bill waived?")
    
    class Meta:
        ordering = ['status', '-assigned_at']
        unique_together = ('bill', 'membership')
        verbose_name = "Bill Membership"
        verbose_name_plural = "Bill Memberships"
    
    def __str__(self):
        return f"{self.membership.member.full_name} - {self.bill.title} ({self.get_status_display()})"
    
    @property
    def amount_paid_total(self):
        from django.db.models import Sum
        return self.charges.aggregate(
            total=Sum('payments__amount_paid',
                     filter=models.Q(payments__status='recorded'))
        )['total'] or 0
    
    @property
    def balance(self):
        paid = self.amount_paid_total
        remaining = self.amount_due - paid - self.amount_waived
        return max(0, remaining)
    
    def update_status_from_payments(self):
        """Auto-update status based on payment amount"""
        if self.status == 'cancelled':
            return
        
        paid = self.amount_paid_total
        remaining = self.amount_due - paid - self.amount_waived
        
        if self.amount_waived > 0 and remaining <= 0:
            self.status = 'waived'
        elif paid <= 0 and self.amount_waived == 0:
            self.status = 'unpaid'
        elif remaining > 0:
            self.status = 'partial'
        else:
            self.status = 'paid'
            self.paid_at = timezone.now()
        
        self.save(update_fields=['status', 'paid_at'])


class RoleSwitch(models.Model):
    """Something a staff role normally can do that a superuser has turned off.

    Only what is off is stored, so an empty table means every role has its usual access.
    """

    ACTIONS = [("view", "See"), ("add", "Add"), ("change", "Change"), ("delete", "Delete")]
    ROLES = [("dean", "Dean"), ("guild", "Guild"), ("association_admin", "Association Admin")]

    role = models.CharField(max_length=32, choices=ROLES)
    section = models.CharField(max_length=100)
    action = models.CharField(max_length=10, choices=ACTIONS)
    turned_off_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="+")
    turned_off_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "section", "action"], name="unique_role_switch"),
        ]

    def __str__(self):
        return f"{self.get_role_display()}: {self.get_action_display()} {self.section}"
