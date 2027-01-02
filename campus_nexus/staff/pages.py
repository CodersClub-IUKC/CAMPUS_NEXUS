"""The staff app's pages that aren't a list of records: reports, imports, calendar and settings."""
import datetime

from django.contrib import admin
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import Http404, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from campus_nexus.models import (
    Announcement,
    Association,
    AssociationPaymentInstruction,
    AuditLog,
    Bill,
    BillMembership,
    Charge,
    Event,
    Feedback,
    MembershipApplication,
    Payment,
    RoleSwitch,
)
from campus_nexus.services import role_switches
from campus_nexus.services.audit import record_audit_event
from campus_nexus.services.import_export import centre

from .sections import get_section, staff_api
from .workspace import ITEMS, NAVIGATION, ROLE_LABELS, get_association, section_url


def _admin_for(model):
    return admin.site._registry[model]


# ---------------------------------------------------------------------
# What needs doing (the bell)
# ---------------------------------------------------------------------
@require_GET
@staff_api
def attention(request):
    """Work that is waiting for this person. Something leaves the list when it is done."""
    found = []

    def add(model, queryset, one, many, query, needs="change"):
        model_admin = _admin_for(model)
        if not (model_admin.has_view_permission(request) and getattr(model_admin, f"has_{needs}_permission")(request)):
            return
        count = queryset.count()
        if count:
            found.append(
                {"count": count, "text": one if count == 1 else many, "icon": ITEMS[f"campus_nexus.{model.__name__}"][1],
                 "url": f"{section_url(model)}{query}"}
            )

    association = get_association(request.user)

    def mine(queryset, field="association"):
        return queryset.filter(**{field: association}) if association else queryset

    add(
        MembershipApplication,
        mine(MembershipApplication.objects.filter(status=MembershipApplication.STATUS_PENDING_APPROVAL)),
        "application is waiting for a decision", "applications are waiting for a decision", "?status__exact=pending_approval",
    )
    add(
        Charge, mine(Charge.objects.filter(is_overdue=True, status__in=("unpaid", "partial"))),
        "charge is overdue", "charges are overdue", "?is_overdue__exact=1", needs="view",
    )
    add(
        Feedback, mine(Feedback.objects.filter(status=Feedback.STATUS_OPEN)),
        "message needs an answer", "messages need an answer", "?status__exact=open",
    )
    add(
        Announcement, mine(Announcement.objects.filter(is_published=False)),
        "announcement is still a draft", "announcements are still drafts", "?is_published__exact=0",
    )
    if association and not association.payment_instructions.filter(is_active=True).exists():
        add(
            AssociationPaymentInstruction, Association.objects.filter(pk=association.pk),
            "thing to set up: tell members how to pay", "", "new", needs="add",
        )
    return JsonResponse({"items": found})


# ---------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------
@require_GET
@staff_api
def calendar(request):
    """Events between two moments. The browser asks for the weeks it shows, in its own time zone."""
    events = _admin_for(Event)
    if not events.has_view_permission(request):
        raise PermissionDenied
    try:
        start, end = (datetime.datetime.fromisoformat(request.GET[name].replace("Z", "+00:00")) for name in ("from", "to"))
        if timezone.is_naive(start) or timezone.is_naive(end) or end - start > datetime.timedelta(days=100):
            raise ValueError
    except (KeyError, ValueError):
        return JsonResponse({"detail": "Choose a month."}, status=400)
    found = (
        events.get_queryset(request)
        .filter(event_date__gte=start, event_date__lt=end)
        .select_related("association")
        .annotate(registered=Count("registrations", filter=Q(registrations__status="registered"), distinct=True))
        .order_by("event_date")[:500]
    )
    return JsonResponse(
        {
            "can_add": bool(events.has_add_permission(request)),
            "events": [
                {
                    "id": event.pk, "title": event.title, "date": event.event_date.isoformat(), "venue": event.venue,
                    "association": event.association.name, "registered": event.registered,
                    "poster": event.poster.url if event.poster else None,
                    "url": f"{section_url(Event)}{event.pk}",
                }
                for event in found
            ],
        }
    )


# ---------------------------------------------------------------------
# Billing report
# ---------------------------------------------------------------------
@require_GET
@staff_api
def billing(request):
    """How each active bill is doing, for one association or all of them."""
    user = request.user
    association = get_association(user)
    if not (user.is_superuser or association) or not role_switches.is_on(request, role_switches.BILLING):
        raise PermissionDenied
    if user.is_superuser and request.GET.get("association"):
        association = Association.objects.filter(pk=request.GET["association"]).first() if request.GET["association"].isdigit() else None
        if association is None:
            raise Http404
    bills = Bill.objects.filter(status="active").select_related("association")
    if association:
        bills = bills.filter(association=association)
    rows = {
        bill.pk: {
            "id": bill.pk, "title": bill.title, "association": bill.association.name, "members": 0,
            "due": 0.0, "collected": 0.0, "waived": 0.0, "left": 0.0,
        }
        for bill in bills
    }
    billed = BillMembership.objects.filter(bill__in=rows).exclude(status="cancelled")
    paid = dict(
        Payment.objects.filter(status="recorded", charge__bill_membership__in=billed)
        .values_list("charge__bill_membership")
        .annotate(total=Sum("amount_paid"))
    )
    owing = []
    for item in billed.select_related("membership__member"):
        row, got = rows[item.bill_id], paid.get(item.pk, 0)
        left = max(0, float(item.amount_due - item.amount_waived - got))
        row["members"] += 1
        row["due"] += float(item.amount_due)
        row["waived"] += float(item.amount_waived)
        row["collected"] += float(got)
        row["left"] += left
        if left:
            owing.append({"id": item.pk, "member": item.membership.member.full_name, "bill": row["title"], "left": left})
    totals = {key: sum(row[key] for row in rows.values()) for key in ("members", "due", "collected", "waived", "left")}
    owing.sort(key=lambda row: (-row["left"], row["member"]))
    return JsonResponse(
        {
            "association": association and {"id": association.pk, "name": association.name},
            "associations": list(Association.objects.order_by("name").values("id", "name")) if user.is_superuser else [],
            "bills": sorted(rows.values(), key=lambda row: (-row["left"], row["title"])),
            "totals": totals,
            "owing": owing[:20],
            "owing_count": len(owing),
            "can_open": bool(_admin_for(Bill).has_view_permission(request)),
        }
    )


# ---------------------------------------------------------------------
# Reminders and reporting a problem
# ---------------------------------------------------------------------
@require_POST
@staff_api
def send_reminders(request):
    """Email everyone whose subscription is overdue, or due within three days."""
    scope = request.POST.get("scope")
    section = get_section(request, "charge")
    if scope not in ("overdue", "due_soon") or not (request.user.is_superuser or get_association(request.user)):
        raise PermissionDenied
    request.GET = request.GET.copy()
    request.GET["scope"] = scope
    section.send_reminders_view(request)
    return JsonResponse({"messages": request._messages})


@require_POST
@staff_api
def report_problem(request):
    from campus_nexus.admin import FeedbackSubmitForm

    form = FeedbackSubmitForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)
    Feedback.objects.create(
        subject=form.cleaned_data["subject"], message=form.cleaned_data["message"],
        submitted_by=request.user, association=get_association(request.user),
    )
    return JsonResponse({"messages": []}, status=201)


# ---------------------------------------------------------------------
# Import and export
# ---------------------------------------------------------------------
PREVIEW_ROWS = 100
FILE_MAKERS = {"csv": centre.export_csv_response, "xlsx": centre.export_excel_response}


def _module(key):
    try:
        return centre.get_spec(key)
    except centre.ImportExportError:
        raise Http404 from None


@require_GET
@staff_api
def modules(request):
    def links(view, key):
        return {kind: reverse(f"staff:{view}", args=[key, kind]) for kind in FILE_MAKERS}

    return JsonResponse(
        {
            "groups": [
                {
                    "label": label,
                    "modules": [
                        {**item, "export": links("download_rows", item["key"]), "template": links("download_template", item["key"])}
                        for item in items
                    ],
                }
                for label, items in centre.modules_for_request(request).items()
            ]
        }
    )


def _download(request, key, kind, template):
    _module(key)
    if kind not in FILE_MAKERS:
        raise Http404
    return FILE_MAKERS[kind](request, key, template=template)


@require_GET
@staff_api
def download_rows(request, key, kind):
    return _download(request, key, kind, template=False)


@require_GET
@staff_api
def download_template(request, key, kind):
    return _download(request, key, kind, template=True)


def _describe_preview(preview):
    # Rows with a problem come first: they are what needs reading.
    rows = sorted(preview["rows"], key=lambda row: row["status"] in ("CREATE", "UPDATE"))
    columns = [name for name in preview["rows"][0]["data"]] if preview["rows"] else []
    return {
        "module": preview["module"], "label": preview["module_label"], "counts": preview["counts"], "columns": columns,
        "rows": [
            {"row": row["row_number"], "status": row["status"], "error": row["error"],
             "values": ["" if row["data"].get(name) is None else str(row["data"].get(name)) for name in columns]}
            for row in rows[:PREVIEW_ROWS]
        ],
        "hidden": max(0, len(rows) - PREVIEW_ROWS),
    }


@require_http_methods(["POST"])
@staff_api
def import_file(request, key):
    """Check a file. Nothing is saved until the import is confirmed."""
    spec = _module(key)
    if not centre.can_import_module(request, spec):
        raise PermissionDenied
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse({"detail": "Choose a CSV or Excel file first."}, status=400)
    try:
        preview = centre.build_preview(request, key, upload, request.POST.get("mode") or "create")
    except centre.ImportExportError as error:
        return JsonResponse({"detail": str(error)}, status=400)
    except PermissionDenied:
        raise
    except Exception:
        return JsonResponse({"detail": "This file couldn't be read. Start from the template and try again."}, status=400)
    request.session[f"import_preview:{key}"] = centre.preview_to_session(preview)
    return JsonResponse(_describe_preview(preview))


@require_POST
@staff_api
def confirm_import(request, key):
    _module(key)
    value = request.session.get(f"import_preview:{key}")
    if not value:
        return JsonResponse({"detail": "This check has expired. Choose the file again."}, status=400)
    try:
        # All or nothing, so a file is never half imported.
        with transaction.atomic():
            summary = centre.commit_preview(request, centre.preview_from_session(value))
    except PermissionDenied:
        raise
    except Exception as error:
        return JsonResponse({"detail": f"Nothing was imported. {centre._clean_error(error)}"}, status=400)
    del request.session[f"import_preview:{key}"]
    return JsonResponse(summary)


# ---------------------------------------------------------------------
# Settings: what each role can do
# ---------------------------------------------------------------------
def _sections_of(role, off):
    """The role's sections in the order its menu lists them, each with its switches."""
    usual = role_switches.usual_access(role)
    by_key = {role_switches.section_key(model): model for model in admin.site._registry}
    menu = [key.lower() for _label, items, more in NAVIGATION[role] for key in [*items, *more]]
    described = []
    for key in sorted(usual, key=lambda key: (key not in menu, menu.index(key) if key in menu else 0)):
        model = by_key.get(key)
        described.append(
            {
                "key": key,
                "label": ITEMS[f"{model._meta.app_label}.{model._meta.object_name}"][0] if model else role_switches.PAGES[key][0],
                "switches": {action: (key, action) not in off for action in usual[key]},
            }
        )
    return described


def _label(key):
    if key in role_switches.PAGES:
        return role_switches.PAGES[key][0]
    return next((label for name, (label, _icon) in ITEMS.items() if name.lower() == key), key)


def _permissions():
    off = {}
    for role, section, action in RoleSwitch.objects.values_list("role", "section", "action"):
        off.setdefault(role, set()).add((section, action))
    people = {role: User.objects.filter(is_active=True, is_superuser=False, **{f"{role}__isnull": False}).count() for role in role_switches.ROLES}
    changes = AuditLog.objects.filter(action__in=("ROLE_SWITCH_ON", "ROLE_SWITCH_OFF", "ROLE_SWITCH_RESET")).select_related("actor")[:12]
    return JsonResponse(
        {
            "roles": [
                {
                    "key": role, "label": ROLE_LABELS[role], "people": people[role],
                    "sections": _sections_of(role, off.get(role, set())), "off": len(off.get(role, ())),
                }
                for role in role_switches.ROLES
            ],
            "changes": [
                {
                    "id": entry.pk, "who": entry.actor.get_full_name() or entry.actor.get_username() if entry.actor else "Someone",
                    "kind": entry.action.rsplit("_", 1)[1].lower(), "role": ROLE_LABELS.get(entry.metadata.get("role"), ""),
                    "what": _label(entry.metadata.get("section", "")), "action": entry.metadata.get("action"),
                    "at": entry.created_at.isoformat(),
                }
                for entry in changes
            ],
        }
    )


@require_http_methods(["GET", "POST"])
@staff_api
@transaction.atomic
def permissions(request):
    """Read the switches, flip one, or put a role back to its usual access. Superusers only."""
    if not request.user.is_superuser:
        raise PermissionDenied
    if request.method == "GET":
        return _permissions()
    role, section, action = (request.POST.get(name, "") for name in ("role", "section", "action"))
    if role not in role_switches.ROLES:
        raise Http404
    switch = RoleSwitch(role=role, section=section, action=action)
    if request.POST.get("reset"):
        if RoleSwitch.objects.filter(role=role).delete()[0]:
            record_audit_event(actor=request.user, action="ROLE_SWITCH_RESET", obj=RoleSwitch(role=role), metadata={"role": role})
        return _permissions()
    if action not in role_switches.usual_access(role).get(section, ()):
        return JsonResponse({"detail": "This isn't part of the role, so there is nothing to switch."}, status=400)
    on = request.POST.get("on") == "1"
    if on:
        changed = RoleSwitch.objects.filter(role=role, section=section, action=action).delete()[0]
    else:
        _switch, changed = RoleSwitch.objects.get_or_create(
            role=role, section=section, action=action, defaults={"turned_off_by": request.user}
        )
    if changed:
        record_audit_event(
            actor=request.user, action="ROLE_SWITCH_ON" if on else "ROLE_SWITCH_OFF", obj=switch,
            metadata={"role": role, "section": section, "action": action},
        )
    return _permissions()
