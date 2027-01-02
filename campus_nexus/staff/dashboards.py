"""
The figures behind each role's dashboard, as plain JSON-ready data.

Each builder only reads what that role already sees in the admin: the Dean gets
finance totals but no individual payments, and the Guild gets no finance at all.
"""
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.contrib import admin
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Min, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from campus_nexus.models import (
    Announcement,
    Association,
    AssociationPaymentInstruction,
    AuditLog,
    Charge,
    Event,
    Expense,
    Faculty,
    GuildCabinet,
    Member,
    Membership,
    MembershipApplication,
    Payment,
)

from campus_nexus.services.role_switches import MONEY as MONEY_PAGE, is_on

from .workspace import ROLE_ASSOCIATION, ROLE_DEAN, ROLE_GUILD, ROLE_SUPERUSER, get_association, section_url

MONEY = DecimalField(max_digits=14, decimal_places=2)
ZERO = Value(Decimal("0"), output_field=MONEY)
OPEN = ("unpaid", "partial")
TREND_MONTHS = 6


def _sum(queryset, field):
    return float(queryset.aggregate(total=Sum(field))["total"] or 0)


def _with_paid(charges):
    """Annotate charges with what has been paid and what is left.

    A subquery, not a join, so that summing amount_due is not multiplied by payments.
    """
    paid = (
        Payment.objects.filter(charge=OuterRef("pk"), status="recorded")
        .order_by()
        .values("charge")
        .annotate(total=Sum("amount_paid"))
        .values("total")
    )
    return charges.annotate(paid=Coalesce(Subquery(paid, output_field=MONEY), ZERO, output_field=MONEY))


def _charge_totals(charges):
    """(billed, still owed) for live charges."""
    billed = owed = Decimal("0")
    for due, paid in _with_paid(charges.exclude(status="cancelled")).values_list("amount_due", "paid"):
        billed += due
        owed += max(due - paid, Decimal("0"))
    return float(billed), float(owed)


def _rate(billed, owed):
    return round((billed - owed) / billed * 100) if billed else None


def _money(charges, payments, expenses):
    billed, owed = _charge_totals(charges)
    collected, spent = _sum(payments, "amount_paid"), _sum(expenses, "amount")
    return {
        "billed": billed,
        "owed": owed,
        "collected": collected,
        "spent": spent,
        "in_hand": collected - spent,
        "rate": _rate(billed, owed),
    }


def _campus_money():
    return _money(
        Charge.objects.all(),
        Payment.objects.filter(status="recorded"),
        Expense.objects.filter(status="recorded"),
    )


def _may_see(request, model):
    return admin.site._registry[model].has_view_permission(request)


def _associations():
    """Every association with its active members and how much of its billing is in."""
    rows = {
        row["id"]: {**row, "billed": Decimal("0"), "owed": Decimal("0")}
        for row in Association.objects.annotate(
            members=Count("memberships", filter=Q(memberships__status="active"))
        ).values("id", "name", "members")
    }
    charges = _with_paid(Charge.objects.exclude(status="cancelled"))
    for association, due, paid in charges.values_list("association_id", "amount_due", "paid"):
        rows[association]["billed"] += due
        rows[association]["owed"] += max(due - paid, Decimal("0"))
    for row in rows.values():
        row["billed"], row["owed"] = float(row["billed"]), float(row["owed"])
        row["rate"] = _rate(row["billed"], row["owed"])
    return sorted(rows.values(), key=lambda row: (-row["members"], row["name"]))


def _month_starts(months=TREND_MONTHS):
    first = timezone.localdate().replace(day=1)
    return [first - relativedelta(months=back) for back in range(months - 1, -1, -1)]


def _member_trend(association_ids):
    """Members who had joined by the end of each of the last six months."""
    ends = [start + relativedelta(months=1) for start in _month_starts()]
    trend = {pk: [0] * len(ends) for pk in association_ids}
    joined = Membership.objects.filter(association_id__in=association_ids, status="active")
    for association, joined_at in joined.values_list("association_id", "joined_at"):
        day = timezone.localtime(joined_at).date()
        for index, end in enumerate(ends):
            if day < end:
                trend[association][index] += 1
    return trend


def _monthly_money(payments, expenses):
    months = [{"month": start.isoformat(), "in": 0.0, "out": 0.0} for start in _month_starts()]
    by_month = {month["month"][:7]: month for month in months}
    since = timezone.now() - relativedelta(months=TREND_MONTHS + 1)
    for key, queryset, when, amount in (
        ("in", payments, "paid_at", "amount_paid"),
        ("out", expenses, "spent_at", "amount"),
    ):
        for moment, value in queryset.filter(**{f"{when}__gte": since}).values_list(when, amount):
            month = by_month.get(timezone.localtime(moment).strftime("%Y-%m"))
            if month:
                month[key] += float(value)
    return months


def _events(queryset, limit):
    upcoming = (
        queryset.filter(event_date__gte=timezone.now())
        .select_related("association")
        .annotate(registered=Count("registrations", filter=Q(registrations__status="registered")))
        .order_by("event_date")[:limit]
    )
    return [
        {
            "id": event.pk,
            "title": event.title,
            "date": event.event_date.isoformat(),
            "venue": event.venue,
            "poster": event.poster.url if event.poster else None,
            "association": event.association.name,
            "registered": event.registered,
            "url": f"{section_url(Event)}{event.pk}",
        }
        for event in upcoming
    ]


def _still_owed(charges):
    """Charges with money left to pay, by their payments rather than their stored status."""
    left = ExpressionWrapper(F("amount_due") - F("paid"), output_field=MONEY)
    return _with_paid(charges.exclude(status="cancelled")).annotate(left=left).filter(left__gt=0)


def open_charges(charges, limit):
    rows = _still_owed(charges).select_related("membership__member", "association").order_by(
        F("due_date").asc(nulls_last=True), "pk"
    )[:limit]
    return [
        {
            "id": charge.pk,
            "member": charge.membership.member.full_name,
            "registration_number": charge.membership.member.registration_number or "",
            "association": charge.association.name,
            "title": charge.title or charge.get_purpose_display(),
            "due_date": charge.due_date.isoformat() if charge.due_date else None,
            "left": float(charge.left),
        }
        for charge in rows
    ]


# What each audit entry reads like after the person's name.
ACTIVITY = {
    "payment_recorded": "recorded a payment",
    "payment_updated": "changed a payment",
    "payment_reversed": "reversed a payment",
    "expense_recorded": "recorded an expense",
    "expense_updated": "changed an expense",
    "expense_deleted": "deleted an expense",
    "fee_created": "added a fee",
    "fee_updated": "changed a fee",
    "fee_deleted": "deleted a fee",
    "membership_created": "added a membership",
    "membership_status_changed": "changed a membership's status",
    "MEMBERSHIP_APPLICATION_CREATED": "applied for membership",
    "MEMBERSHIP_APPLICATION_APPROVED": "approved an application",
    "MEMBERSHIP_APPLICATION_REJECTED": "turned down an application",
    "MEMBERSHIP_APPLICATION_CANCELLED": "cancelled an application",
    "EVENT_REGISTRATION_CREATED": "registered for an event",
    "ROLE_SWITCH_ON": "turned a permission on",
    "ROLE_SWITCH_OFF": "turned a permission off",
    "ROLE_SWITCH_RESET": "put a role back to its usual access",
    "EVENT_REGISTRATION_CANCELLED": "cancelled an event registration",
}


def _activity(limit=5):
    entries = AuditLog.objects.select_related("actor", "association").order_by("-created_at")[:limit]
    return [
        {
            "id": entry.pk,
            "who": (entry.actor.get_full_name() or entry.actor.get_username()) if entry.actor else "Campus Nexus",
            "what": ACTIVITY.get(entry.action, entry.action.replace("_", " ").lower()),
            "amount": entry.metadata.get("amount_paid") if isinstance(entry.metadata, dict) else None,
            "where": entry.association.name if entry.association else "",
            "at": entry.created_at.isoformat(),
        }
        for entry in entries
    ]


def _waiting():
    """Work that only a person can move on. Nothing is listed when there is nothing to do."""
    pending = MembershipApplication.objects.filter(status=MembershipApplication.STATUS_PENDING_APPROVAL)
    count, oldest = pending.aggregate(n=Count("id"), oldest=Min("created_at")).values()
    days = (timezone.now() - oldest).days if oldest else 0
    overdue = Charge.objects.filter(is_overdue=True, status__in=OPEN)
    unready = Association.objects.exclude(payment_instructions__is_active=True).count()
    items = [
        {
            "count": count,
            "title": "Applications to review" if count != 1 else "Application to review",
            "detail": "All arrived today" if days == 0 else f"Oldest is {days} day{'s' if days != 1 else ''} old",
            "url": f"{section_url(MembershipApplication)}?status__exact=pending_approval",
        },
        {
            "count": overdue.count(),
            "title": "Overdue charges",
            "detail": f"In {overdue.values('association').distinct().count()} of the associations",
            "url": f"{section_url(Charge)}?is_overdue__exact=1",
        },
        {
            "count": unready,
            "title": "Associations to set up" if unready != 1 else "Association to set up",
            "detail": "No payment instructions yet",
            "url": section_url(AssociationPaymentInstruction),
        },
    ]
    return [item for item in items if item["count"]]


def superuser(request):
    associations = _associations()
    largest = associations[:5]
    trends = _member_trend([row["id"] for row in largest])
    collected = dict(
        Payment.objects.filter(status="recorded", membership__association__in=[row["id"] for row in largest])
        .values_list("membership__association")
        .annotate(total=Sum("amount_paid"))
    )
    month = timezone.localdate()
    active = Membership.objects.filter(status="active")
    return {
        "active_memberships": active.count(),
        "joined_this_month": active.filter(joined_at__year=month.year, joined_at__month=month.month).count(),
        "waiting": _waiting(),
        "associations": associations,
        "largest": [
            {**row, "trend": trends[row["id"]], "collected": float(collected.get(row["id"], 0))} for row in largest
        ],
        "money": _campus_money(),
        "activity": _activity(),
    }


def dean(request):
    faculties = [
        {"name": name, "members": total}
        for name, total in Faculty.objects.annotate(total=Count("member"))
        .filter(total__gt=0)
        .order_by("-total", "name")
        .values_list("name", "total")
    ]
    members = Member.objects.count()
    with_money = is_on(request, MONEY_PAGE)
    associations = _associations()
    if not with_money:
        associations = [{**row, "billed": 0, "owed": 0, "rate": None} for row in associations]
    return {
        "money": _campus_money() if with_money else None,
        "associations": associations,
        "members": members,
        "faculties": faculties,
        "without_faculty": members - sum(row["members"] for row in faculties),
        "events": _events(Event.objects.all(), 4) if _may_see(request, Event) else [],
    }


def guild(request):
    cabinet = (
        GuildCabinet.objects.filter(is_active=True).order_by("-created_at").first()
        if _may_see(request, GuildCabinet)
        else None
    )
    executives = cabinet.executives.select_related("member").order_by("sort_order", "pk")[:4] if cabinet else []
    announcements = Announcement.objects.order_by("-created_at")
    if not _may_see(request, Announcement):
        announcements = announcements.none()
    drafts = announcements.filter(is_published=False)
    latest = list(drafts[:2])
    latest += list(announcements.filter(is_published=True)[: 4 - len(latest)])
    return {
        "events": _events(Event.objects.all(), 6) if _may_see(request, Event) else [],
        "draft_count": drafts.count(),
        "announcement_count": announcements.count(),
        "announcements": [
            {
                "id": item.pk,
                "title": item.title,
                "audience": item.get_audience_display(),
                "published": item.is_published,
                "at": item.created_at.isoformat(),
                "url": f"{section_url(Announcement)}{item.pk}",
            }
            for item in latest
        ],
        "cabinet": cabinet and {"name": cabinet.name, "year": cabinet.year},
        "executives": [
            {
                "id": person.pk,
                "name": person.member.full_name,
                "position": person.get_position_type_display()
                + (f", {person.ministry}" if person.ministry else ""),
                "photo": next((p.url for p in (person.photo, person.member.photo) if p), None),
            }
            for person in executives
        ],
        "members": Member.objects.count(),
        "associations": Association.objects.count(),
    }


def association_admin(request):
    association = get_association(request.user)
    charges = Charge.objects.filter(association=association)
    payments = Payment.objects.filter(membership__association=association, status="recorded")
    expenses = Expense.objects.filter(association=association, status="recorded")

    # One state per billed member, across everything they have been billed for.
    billed = {}
    for membership, due, paid in _with_paid(charges.exclude(status="cancelled")).values_list(
        "membership_id", "amount_due", "paid"
    ):
        left, seen = billed.get(membership, (Decimal("0"), Decimal("0")))
        billed[membership] = (left + max(due - paid, Decimal("0")), seen + paid)
    paid_up = sum(1 for left, _ in billed.values() if left <= 0)
    part_paid = sum(1 for left, seen in billed.values() if left > 0 and seen > 0)

    owed = _still_owed(charges) if _may_see(request, Charge) else charges.none()
    latest = payments if _may_see(request, Payment) else payments.none()
    with_money = is_on(request, MONEY_PAGE)
    return {
        "money": _money(charges, payments, expenses) if with_money else None,
        "members": Membership.objects.filter(association=association, status="active").count(),
        "billed_members": {"paid": paid_up, "part": part_paid, "unpaid": len(billed) - paid_up - part_paid},
        "open_charges": open_charges(charges, limit=6) if _may_see(request, Charge) else [],
        "open_charge_count": owed.count(),
        "overdue_count": owed.filter(due_date__lt=timezone.localdate()).count(),
        "months": _monthly_money(payments, expenses) if with_money else [],
        "payments": [
            {
                "id": payment.pk,
                "member": payment.membership.member.full_name,
                "amount": float(payment.amount_paid),
                "method": payment.get_payment_method_display(),
                "at": payment.paid_at.isoformat(),
            }
            for payment in latest.select_related("membership__member").order_by("-paid_at", "-pk")[:5]
        ],
        "events": _events(Event.objects.filter(association=association), 4) if _may_see(request, Event) else [],
    }


BY_ROLE = {
    ROLE_SUPERUSER: superuser,
    ROLE_DEAN: dean,
    ROLE_GUILD: guild,
    ROLE_ASSOCIATION: association_admin,
}
