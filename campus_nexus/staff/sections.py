"""
Every admin section, as JSON.

One set of views serves all registered models by running the section's own
ModelAdmin: its changelist, its add and change views, its actions. Permissions,
scoping, forms, validation, emails and history therefore stay in admin.py, and a
change made there reaches the staff app without touching this file.
"""
import copy
import datetime
import re
from decimal import Decimal
from functools import wraps

from django import forms
from django.contrib import admin
from django.contrib.admin.helpers import AdminReadonlyField
from django.contrib.admin.options import IncorrectLookupParameters
from django.contrib.admin.utils import flatten_fieldsets, label_for_field, lookup_field
from django.contrib.admin.widgets import RelatedFieldWidgetWrapper
from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.contrib.messages import constants as levels
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.core.files.base import File
from django.db import models
from django.http import Http404, HttpResponse, JsonResponse
from django.template.response import TemplateResponse
from django.utils import timezone
from django.utils.html import strip_tags
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from campus_nexus.admin_views import attach_bill_to_members, waive_bill_membership

from .workspace import item_label

# A choice list longer than this is searched on the server instead of sent whole.
CHOICE_LIMIT = 40
# An inline list longer than this is opened as its own section instead.
INLINE_LIMIT = 25
# Shown as buttons by the app, not as a field full of HTML.
HIDDEN_READONLY = {"portal_account_actions"}


# ---------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------
class MessageCollector(list):
    """Stands in for Django's message storage, so notices go back in the reply."""

    def add(self, level, message, extra_tags=""):
        kind = "error" if level >= levels.ERROR else "warning" if level >= levels.WARNING else "success"
        self.append({"kind": kind, "text": strip_tags(str(message))})


class Saved(HttpResponse):
    """What an admin view returns here once it has saved."""

    def __init__(self, obj=None):
        super().__init__()
        self.obj = obj


def staff_api(view):
    @wraps(view)
    @never_cache
    def wrapped(request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return JsonResponse({"detail": "Sign in first."}, status=401)
        if not (user.is_active and user.is_staff):
            return JsonResponse({"detail": "This account can't use the staff app."}, status=403)
        storage, request._messages = request._messages, MessageCollector()
        try:
            # Times travel as UTC; the browser shows them in the reader's own time.
            with timezone.override(datetime.timezone.utc):
                return view(request, *args, **kwargs)
        except ValidationError as error:
            # Some rules are only checked while saving. The save has already been rolled back.
            errors = error.message_dict if hasattr(error, "error_dict") else {"": error.messages}
            return JsonResponse({"errors": {"" if k == "__all__" else k: v for k, v in errors.items()}, "detail": " ".join(error.messages)}, status=400)
        except PermissionDenied as error:
            return JsonResponse({"detail": str(error) or "Your role can't do this."}, status=403)
        except Http404:
            return JsonResponse({"detail": "This record doesn't exist, or your role can't see it."}, status=404)
        finally:
            request._messages = storage

    return wrapped


def get_section(request, name):
    """A private copy of the section's ModelAdmin, so nothing set here leaks to other requests."""
    for model, model_admin in admin.site._registry.items():
        if model._meta.model_name == name:
            section = copy.copy(model_admin)
            section.response_add = lambda request, obj, *args, **kwargs: Saved(obj)
            section.response_change = lambda request, obj, *args, **kwargs: Saved(obj)
            section.list_per_page = 30
            section.response_delete = lambda request, *args, **kwargs: Saved()
            if not section.has_view_permission(request) and not section.has_add_permission(request):
                raise PermissionDenied
            return section
    raise Http404


def get_object(request, section, pk):
    request.charges_are_current = True
    obj = section.get_object(request, str(pk))
    if obj is None:
        raise Http404
    if not section.has_view_permission(request, obj):
        raise PermissionDenied
    return obj


def takes_new_records(request, section):
    """Some add forms have nothing to fill in, because the system makes those records itself."""
    if not section.has_add_permission(request):
        return False
    shown = set(flatten_fieldsets(section.get_fieldsets(request)))
    return bool(shown - set(section.get_readonly_fields(request)) or section.inlines)


def describe(request, section):
    options = section.model._meta
    return {
        "name": options.model_name,
        "title": item_label(request, section.model),
        "one": str(options.verbose_name).lower(),
        "can_add": takes_new_records(request, section),
    }


# ---------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------
IMAGE = re.compile(r'<img[^>]+src="([^"]+)"')
MONEY = re.compile(r"amount|balance|^paid$|paid_total|paid_col|_fee$|fees_collected")
STATUS_FIELDS = {"status", "payment_status", "eligibility_status", "portal_account_status"}


NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def tidy_label(text):
    """Labels come as "Portal Account Status" or "national id number". Show both as a sentence would."""
    words = str(text).strip().split(" ")
    words = [words[0][:1].upper() + words[0][1:]] + [w.lower() if w.istitle() else w for w in words[1:]]
    return " ".join("ID" if word == "id" else word for word in words)


def cell(value, field=None, name=""):
    """Describe one value so the app can draw it: {"type": ..., "value": ...}."""
    if value is None or value == "":
        return {"type": "empty", "value": None}
    if field is not None and getattr(field, "flatchoices", None):
        text = str(dict(field.flatchoices).get(value, value))
        return {"type": "status" if name in STATUS_FIELDS else "text", "value": text}
    if isinstance(value, bool):
        return {"type": "bool", "value": value}
    if isinstance(value, datetime.datetime):
        return {"type": "datetime", "value": value.isoformat()}
    if isinstance(value, datetime.date):
        return {"type": "date", "value": value.isoformat()}
    if isinstance(value, File):
        if not value:
            return {"type": "empty", "value": None}
        return {"type": "image" if isinstance(field, models.ImageField) else "file", "value": value.url}
    if isinstance(value, Decimal) or (isinstance(value, (int, float)) and MONEY.search(name)):
        return {"type": "money", "value": float(value)}
    if isinstance(value, (int, float)):
        return {"type": "number", "value": value}
    if isinstance(value, models.Manager):
        return {"type": "text", "value": ", ".join(str(item) for item in value.all()[:20]) or "None"}
    if isinstance(value, (dict, list)):
        pairs = value.items() if isinstance(value, dict) else enumerate(value, 1)
        return {"type": "text", "value": "\n".join(f"{key}: {item}" for key, item in pairs) or "None"}
    text = str(value)
    if "<" in text and hasattr(value, "__html__"):
        image = IMAGE.search(text)
        if image:
            return {"type": "image", "value": image.group(1)}
        text = strip_tags(text).strip()
    if text in ("—", "-", ""):
        return {"type": "empty", "value": None}
    if MONEY.search(name) and NUMBER.match(text):
        return {"type": "money", "value": float(text)}
    if name in STATUS_FIELDS:
        return {"type": "status", "value": text.replace("_", " ").capitalize() if "_" in text else text}
    return {"type": "text", "value": text}


def read(name, obj, section):
    try:
        field, _attr, value = lookup_field(name, obj, section)
    except (ObjectDoesNotExist, AttributeError, ValueError):
        return {"type": "empty", "value": None}
    return cell(value, field, name if isinstance(name, str) else getattr(name, "__name__", ""))


# ---------------------------------------------------------------------
# Lists
# ---------------------------------------------------------------------
ACTION_LABELS = {
    "approve_selected": "Approve",
    "reject_selected": "Turn down",
    "rotate_verification_tokens": "Replace verification code",
    "send_subscription_reminders_selected": "Send reminder",
    "activate_bills": "Activate",
    "cancel_bills": "Cancel bill",
    "attach_to_selective_members": "Choose members to bill",
    "attach_to_all_active_members": "Bill all active members",
    "waive_selected_bills": "Waive",
    "unwaive_bills": "Undo waiver",
    "delete_selected": "Delete",
}
# What people should know before they go ahead.
ACTION_CONFIRMS = {
    "approve_selected": "Approving may bill the applicant and emails them the result.",
    "reject_selected": "The applicant is told their application was turned down.",
    "rotate_verification_tokens": "Membership cards already printed or shared stop working.",
    "send_subscription_reminders_selected": "Each member gets an email.",
    "cancel_bills": "Members can no longer be billed with it.",
    "attach_to_all_active_members": "Every active member of the association is billed.",
    "waive_selected_bills": "Whatever is left to pay is written off.",
    "unwaive_bills": "Members owe the waived amount again.",
}
# These open a page of their own, one record at a time.
ACTION_PAGES = {"attach_to_selective_members": "attach"}
# What to ask for along with a yes.
ACTION_REASONS = {
    "reject_selected": "Reason (the applicant can see it)",
    "waive_selected_bills": "Why is this being waived?",
}
DANGER = {"delete_selected", "reject_selected", "cancel_bills"}


def describe_actions(request, section):
    found = []
    for name, (_function, _name, description) in section.get_actions(request).items():
        label = str(description) % {"verbose_name_plural": section.model._meta.verbose_name_plural}
        found.append(
            {
                "name": name,
                "label": ACTION_LABELS.get(name, label),
                "confirm": ACTION_CONFIRMS.get(name, ""),
                "page": ACTION_PAGES.get(name),
                "danger": name in DANGER,
                "reason": ACTION_REASONS.get(name, ""),
            }
        )
    return found


@require_GET
@staff_api
def section_list(request, name):
    section = get_section(request, name)
    if not section.has_view_permission(request):
        raise PermissionDenied
    try:
        changelist = section.get_changelist_instance(request)
        # Opening the list brings subscription charges up to date. Once per visit is enough.
        request.charges_are_current = True
    except IncorrectLookupParameters:
        return JsonResponse({"detail": "That filter isn't valid."}, status=400)

    columns = []
    for index, column in enumerate(changelist.list_display):
        if column == "action_checkbox":
            continue
        label = str(label_for_field(column, section.model, section))
        columns.append(
            {
                "name": str(column),
                "label": tidy_label(label) if label != "__str__" else "Name",
                "sort": index if changelist.get_ordering_field(column) else None,
            }
        )
    filters = []
    for spec in changelist.filter_specs:
        choices = [
            {"label": str(choice["display"]), "query": choice["query_string"].lstrip("?"), "selected": bool(choice["selected"])}
            for choice in spec.choices(changelist)
            if "query_string" in choice
        ]
        filters.append({"title": str(spec.title), "choices": choices})
    actions = describe_actions(request, section)
    return JsonResponse(
        {
            "section": describe(request, section),
            "columns": columns,
            "rows": [
                {
                    "id": obj.pk,
                    "name": str(obj),
                    "cells": [read(column, obj, section) for column in changelist.list_display if column != "action_checkbox"],
                }
                for obj in changelist.result_list
            ],
            "count": changelist.result_count,
            "total": changelist.full_result_count,
            "page": changelist.page_num,
            "pages": changelist.paginator.num_pages,
            "searchable": bool(changelist.search_fields),
            "filters": filters,
            "filtered": bool(changelist.has_active_filters),
            "ordering": {str(key): value for key, value in changelist.get_ordering_field_columns().items()},
            "actions": actions,
            "messages": request._messages,
        }
    )


@require_POST
@staff_api
def section_action(request, name):
    """Run one of the section's actions on the chosen records."""
    section = get_section(request, name)
    chosen = section.get_actions(request).get(request.POST.get("action"))
    if chosen is None:
        raise PermissionDenied
    function, action, _description = chosen
    records = section.get_queryset(request).filter(pk__in=request.POST.getlist("id"))
    if not records:
        raise Http404
    if action == "delete_selected":
        _gone, counts, missing, protected = section.get_deleted_objects(records, request)
        if missing:
            raise PermissionDenied(f"Your role can't delete the linked {', '.join(sorted(missing))}.")
        if protected:
            return JsonResponse({"detail": "Other records still depend on these, so they can't be deleted."}, status=400)
        total = len(records)
        section.log_deletions(request, records)
        section.delete_queryset(request, records)
        request._messages.add(levels.SUCCESS, f"Deleted {total} {section.model._meta.verbose_name_plural if total != 1 else section.model._meta.verbose_name}.")
    elif action == "reject_selected":
        reason = (request.POST.get("reason") or "").strip()
        applications = list(records)
        for application in applications:
            application.rejection_reason = reason or application.rejection_reason
        function(section, request, applications)
    elif action == "waive_selected_bills":
        for record in records:
            if waive_bill_membership(request, record.pk).status_code == 403:
                raise PermissionDenied
    else:
        function(section, request, records)
    return JsonResponse({"messages": request._messages})


# ---------------------------------------------------------------------
# Forms
# ---------------------------------------------------------------------
# Choices that depend on another answer in the same form: (the other field, how to find matching records).
DEPENDS_ON = {
    ("event", "posted_by"): ("association", lambda records, value: records.filter(association_id=value)),
    ("payment", "fee"): ("membership", lambda records, value: records.filter(association__memberships=value)),
}


def _tie_choices(name, groups):
    fields = {field["name"]: field for field in _flat(groups)}
    for (section, child), (parent, _match) in DEPENDS_ON.items():
        if section == name and child in fields and fields.get(parent, {}).get("kind") == "choice" and fields[child]["kind"] == "choice":
            chosen = [choice for choice in fields[child]["choices"] if choice["value"] == fields[child]["value"]]
            fields[child].update(depends_on=parent, remote=True, choices=chosen)


def _choices(field):
    return [
        {"value": str(value), "label": str(label)}
        for value, label in field.choices
        if not isinstance(label, (list, tuple)) and value not in ("", None)
    ]


def _labels(field, values):
    key = field.to_field_name or "pk"
    found = field.queryset.filter(**{f"{key}__in": [value for value in values if value not in ("", None)]})
    return [{"value": str(field.prepare_value(obj)), "label": field.label_from_instance(obj)} for obj in found]


def describe_field(bound, with_choices=True):
    """One form field: what to draw, what it holds, and the name to send it back under."""
    field, widget = bound.field, bound.field.widget
    related = None
    if isinstance(widget, RelatedFieldWidgetWrapper):
        related = widget.rel.model._meta.model_name
        widget = widget.widget
    value = bound.value()
    described = {
        "name": bound.html_name,
        "label": tidy_label(bound.label or ""),
        "help": strip_tags(str(field.help_text or "")),
        "required": bool(field.required),
        "disabled": bool(field.disabled),
        "kind": "text",
        "value": "" if value is None else value,
    }
    if isinstance(field, ReadOnlyPasswordHashField):
        described.update(kind="password_hash", value="")
    elif widget.is_hidden:
        described.update(kind="hidden", value=str(described["value"]))
    elif isinstance(field, (forms.ModelChoiceField, forms.ModelMultipleChoiceField)):
        many = isinstance(field, forms.ModelMultipleChoiceField)
        values = [str(field.prepare_value(item)) for item in (value or [])] if many else [field.prepare_value(value)]
        described.update(kind="many" if many else "choice", related=related)
        described["value"] = values if many else ("" if values[0] is None else str(values[0]))
        # The key that lists are shared under, whatever row of an inline this is.
        described["source"] = re.sub(r"-(\d+|__prefix__)-", "-", bound.html_name)
        if field.queryset.count() > CHOICE_LIMIT and not many:
            described.update(remote=True, choices=_labels(field, values))
        elif with_choices:
            described["choices"] = _choices(field)
    elif isinstance(field, forms.MultipleChoiceField):
        described.update(kind="many", choices=_choices(field), value=[str(item) for item in value or []])
    elif isinstance(field, forms.ChoiceField):
        described.update(kind="choice", choices=_choices(field), value="" if value is None else str(value))
    elif isinstance(field, forms.BooleanField):
        described.update(kind="bool", value=bool(field.to_python(value)))
    elif isinstance(field, forms.SplitDateTimeField):
        if isinstance(value, (list, tuple)):
            value = " ".join(str(part or "") for part in value).strip()
        described.update(kind="datetime", value=value.isoformat() if hasattr(value, "isoformat") else value or "")
    elif isinstance(field, forms.DateField):
        described.update(kind="date", value=value.isoformat() if hasattr(value, "isoformat") else value or "")
    elif isinstance(field, forms.FileField):
        current = value if isinstance(value, File) and value else None
        described.update(
            kind="image" if isinstance(field, forms.ImageField) else "file",
            value=current.url if current else "",
            clearable=bool(current) and not field.required,
        )
    elif isinstance(field, (forms.IntegerField, forms.DecimalField, forms.FloatField)):
        described.update(kind="number", value="" if value is None else str(value))
    else:
        described["value"] = str(widget.format_value(value) or "") if value not in (None, "") else ""
        if isinstance(field, forms.JSONField) and not isinstance(value, str):
            described["value"] = str(field.prepare_value(value))
        if isinstance(widget, forms.PasswordInput):
            described.update(kind="password", value="")
        elif isinstance(widget, forms.Textarea):
            described["kind"] = "textarea"
        elif isinstance(field, forms.EmailField):
            described["kind"] = "email"
        described["max"] = getattr(field, "max_length", None)
    return described


def describe_fieldsets(fieldsets, section, obj, with_choices=True):
    groups = []
    for fieldset in fieldsets:
        fields = []
        for line in fieldset:
            for item in line:
                if isinstance(item, AdminReadonlyField):
                    name = item.field["name"]
                    plain = name if isinstance(name, str) else getattr(name, "__name__", "")
                    if plain in HIDDEN_READONLY:
                        continue
                    shown = read(name, obj, section) if obj is not None and obj.pk else {"type": "empty", "value": None}
                    if obj is None or not obj.pk:
                        # A new record has nothing to show yet, except defaults set by the form.
                        continue
                    label = str(item.field["label"])
                    fields.append({"kind": "readonly", "name": plain, "label": tidy_label(label), "cell": shown})
                else:
                    fields.append(describe_field(item.field, with_choices))
        if fields:
            groups.append(
                {
                    "title": str(fieldset.name or ""),
                    "description": strip_tags(str(fieldset.description or "")),
                    "fields": fields,
                }
            )
    return groups


def _flat(groups):
    return [field for group in groups for field in group["fields"]]


def describe_inline(request, inline):
    formset, options = inline.formset, inline.opts
    described = {
        "prefix": formset.prefix,
        "title": str(options.verbose_name_plural)[:1].upper() + str(options.verbose_name_plural)[1:],
        "one": str(options.verbose_name),
        "section": options.model._meta.model_name,
        "initial": formset.initial_form_count(),
        "max": options.get_max_num(request) if options.max_num is not None else None,
        "can_add": bool(inline.has_add_permission),
        "can_delete": bool(formset.can_delete and inline.has_delete_permission),
        "errors": [str(error) for error in formset.non_form_errors()],
        "rows": [],
        "template": None,
    }
    if described["initial"] > INLINE_LIMIT and not formset.is_bound:
        return {**described, "elsewhere": True, "can_add": False}
    for row in inline:
        groups = list(row)
        is_template = row.form.prefix.endswith("__prefix__")
        fields = _flat(describe_fieldsets(groups, row.model_admin if hasattr(row, "model_admin") else options, row.original, is_template))
        hidden = [
            {"name": bound.html_name, "value": "" if bound.value() is None else str(bound.value())}
            for bound in row.form.hidden_fields()
        ]
        if is_template:
            described["template"] = {"fields": fields, "hidden": hidden}
        elif row.original is not None or formset.is_bound:
            described["rows"].append({"id": row.original.pk if row.original else None, "name": str(row.original or ""), "fields": fields, "hidden": hidden})
    if described["template"] is None:
        # Nobody may add rows, so the choices have to come with the rows themselves.
        for row, source in zip(described["rows"], inline):
            row["fields"] = _flat(describe_fieldsets(list(source), options, source.original))
    return described


def form_errors(context):
    """Every complaint, under the name of the field it belongs to. "" is the whole form."""
    form = context["adminform"].form
    errors = {form.add_prefix(name) if name != "__all__" else "": list(map(str, found)) for name, found in form.errors.items()}
    for inline in context["inline_admin_formsets"]:
        formset = inline.formset
        general = [str(error) for error in formset.non_form_errors()]
        for row in formset.forms:
            for name, found in row.errors.items():
                if name == "__all__":
                    general += map(str, found)
                else:
                    errors[row.add_prefix(name)] = list(map(str, found))
        if general:
            errors[formset.prefix] = general
    if not errors:
        errors[""] = ["That didn't save. Check the form and try again."]
    return errors


@require_http_methods(["GET", "POST"])
@staff_api
def bill_members(request, pk):
    """Members who can still be added to a bill, and adding them."""
    section = get_section(request, "bill")
    bill = get_object(request, section, pk)
    if not section.has_change_permission(request, bill):
        raise PermissionDenied
    if request.method == "POST":
        if attach_bill_to_members(request, pk).status_code == 403:
            raise PermissionDenied
        return JsonResponse({"messages": request._messages})
    eligible = (
        bill.association.memberships.filter(status="active")
        .exclude(bills__bill=bill)
        .select_related("member")
        .order_by("member__first_name", "member__last_name")
    )
    return JsonResponse(
        {
            "bill": bill.title,
            "amount": float(bill.amount),
            "members": [
                {"id": m.pk, "name": m.member.full_name, "number": m.member.registration_number or ""} for m in eligible
            ],
        }
    )


# Extra things a person can do from a record's own page.
def record_tools(request, section, obj):
    tools = [action for action in describe_actions(request, section) if action["name"] != "delete_selected"]
    name = section.model._meta.model_name
    if name == "membershipapplication" and obj.status != "pending_approval":
        tools = []
    elif name == "billmembership":
        waived = obj.status == "waived"
        tools = [tool for tool in tools if (tool["name"] == "unwaive_bills") == waived]
        if obj.status == "paid":
            tools = []
    elif name == "bill":
        unwanted = {"draft": set(), "active": {"activate_bills", "attach_to_all_active_members"}}.get(
            obj.status, {"activate_bills", "cancel_bills", "attach_to_all_active_members", "attach_to_selective_members"}
        )
        tools = [tool for tool in tools if tool["name"] not in unwanted]
    elif name == "charge" and (obj.purpose != "subscription_fee" or obj.balance <= 0):
        tools = []
    elif name == "member" and section._can_manage_portal_account(request):

        def tool(key, label, confirm="", danger=False):
            return {"name": key, "label": label, "confirm": confirm, "page": None, "danger": danger, "reason": "", "record_only": True}

        if not obj.user_id:
            tools.append(tool("activate", "Activate portal account", "They get an email with a link to set a password."))
        elif obj.user.is_active:
            tools.append(tool("send_setup_link", "Email a password link", "They get an email with a link to set a new password."))
            tools.append(tool("disable", "Turn off portal access", "They can't sign in to the member portal until you turn it on again.", True))
        else:
            tools.append(tool("enable", "Turn on portal access"))
            tools.append(tool("send_setup_link", "Email a password link", "They get an email with a link to set a new password."))
    return tools


RECORD_VIEWS = {
    "activate": "activate_portal_account_view",
    "send_setup_link": "send_portal_setup_link_view",
    "disable": "disable_portal_account_view",
    "enable": "enable_portal_account_view",
}


@require_POST
@staff_api
def record_tool(request, name, pk, tool):
    """Member portal account buttons."""
    section = get_section(request, name)
    get_object(request, section, pk)
    view = getattr(section, RECORD_VIEWS.get(tool, ""), None)
    if view is None:
        raise Http404
    view(request, str(pk))
    return JsonResponse({"messages": request._messages})


@require_POST
@staff_api
def set_password(request, pk):
    """Give someone a new password, under the same rules as the classic admin."""
    section = get_section(request, "user")
    get_object(request, section, pk)
    response = section.user_change_password(request, str(pk))
    if isinstance(response, TemplateResponse):
        errors = response.context_data["form"].errors
        return JsonResponse({"errors": {"" if name == "__all__" else name: list(map(str, found)) for name, found in errors.items()}}, status=400)
    return JsonResponse({"messages": request._messages})


def _split_payment(groups):
    """A payment is for a fee, or for something one-off. Keep the one-off details apart, so nobody fills in both."""
    one_off = ("purpose", "title", "amount_due", "due_date")
    fields = _flat(groups)
    apart = [field for field in fields if field["name"] in one_off]
    if len(apart) < len(one_off):
        return groups
    return [
        {"title": "", "description": "", "fields": [field for field in fields if field["name"] not in one_off]},
        {"title": "Not for a listed fee?", "description": "Say what the payment is for and how much is due.", "fields": apart},
    ]


@require_http_methods(["GET", "POST"])
@staff_api
def section_form(request, name, pk=None):
    """Read or save the add form, or one record's page."""
    section = get_section(request, name)
    if pk is None:
        if not takes_new_records(request, section):
            raise PermissionDenied
        response = section.add_view(request)
    else:
        get_object(request, section, pk)
        response = section.change_view(request, str(pk))

    if isinstance(response, Saved):
        obj = response.obj
        return JsonResponse(
            {"id": obj.pk, "name": str(obj), "messages": request._messages}, status=201 if pk is None else 200
        )
    if not isinstance(response, TemplateResponse) or "adminform" not in (response.context_data or {}):
        raise Http404
    context = response.context_data
    if request.method == "POST":
        return JsonResponse({"errors": form_errors(context)}, status=400)

    obj = context.get("original")
    # An inline can be edited by someone who can only view the record itself.
    inlines = [describe_inline(request, inline) for inline in context["inline_admin_formsets"]]
    groups = describe_fieldsets(context["adminform"], section, obj)
    _tie_choices(name, groups)
    if name == "payment":
        groups = _split_payment(groups)
    editable = any(field["kind"] not in ("readonly", "hidden") for field in _flat(groups)) or any(
        inline["can_add"] or inline["can_delete"] for inline in inlines
    )
    options = section.model._meta
    return JsonResponse(
        {
            "section": describe(request, section),
            "id": obj.pk if obj else None,
            "name": str(obj) if obj else f"New {str(options.verbose_name).lower()}",
            "picture": next(
                (
                    getattr(obj, field.name).url
                    for field in options.fields
                    if obj and isinstance(field, models.ImageField) and getattr(obj, field.name)
                ),
                None,
            ),
            "groups": groups,
            "inlines": inlines,
            "can_save": bool(editable and (context["has_change_permission"] if obj else context["has_add_permission"])),
            "can_delete": bool(obj and section.has_delete_permission(request, obj)),
            "tools": record_tools(request, section, obj) if obj else [],
            "facts": [{"label": tidy_label(card["label"]), "value": str(card["value"])} for card in context.get("stats_cards") or []],
            "password_url": f"/staff/user/{obj.pk}/password"
            if obj and options.label == "auth.User" and section.has_change_permission(request, obj)
            else None,
        }
    )


def _find_field(request, section, obj, source):
    """The form field behind a choice list, on the main form or on an inline."""
    prefix, _, name = source.rpartition("-")
    if not prefix:
        form = section.get_form(request, obj, change=obj is not None)(instance=obj)
        return form.fields.get(name)
    for formset, _inline in section.get_formsets_with_inlines(request, obj):
        if formset.get_default_prefix() == prefix:
            return formset(instance=obj).empty_form.fields.get(name)
    return None


@require_GET
@staff_api
def section_choices(request, name):
    """Search one field's choices, within what the form would accept."""
    section = get_section(request, name)
    pk = request.GET.get("id")
    obj = get_object(request, section, pk) if pk else None
    if obj is None and not section.has_add_permission(request):
        raise PermissionDenied
    field = _find_field(request, section, obj, request.GET.get("field", ""))
    if not isinstance(field, forms.ModelChoiceField):
        raise Http404
    query = request.GET.get("q", "").strip()[:100]
    records = field.queryset
    _parent, match = DEPENDS_ON.get((name, request.GET.get("field")), (None, None))
    within = request.GET.get("within", "")
    if match and within.isdigit():
        records = match(records, within).distinct()
    if query:
        related = admin.site._registry.get(records.model)
        if related is not None and related.get_search_fields(request):
            matches, duplicates = related.get_search_results(request, records, query)
            records = matches.distinct() if duplicates else matches
        else:
            words = query.lower().split()
            found = [obj for obj in records if all(word in field.label_from_instance(obj).lower() for word in words)][:20]
            return JsonResponse({"choices": [{"value": str(field.prepare_value(o)), "label": field.label_from_instance(o)} for o in found]})
    return JsonResponse(
        {"choices": [{"value": str(field.prepare_value(o)), "label": field.label_from_instance(o)} for o in records[:20]]}
    )


@require_http_methods(["GET", "POST"])
@staff_api
def section_delete(request, name, pk):
    """GET says what else would go. POST deletes."""
    section = get_section(request, name)
    obj = get_object(request, section, pk)
    if not section.has_delete_permission(request, obj):
        raise PermissionDenied
    if request.method == "GET":
        _gone, counts, missing, protected = section.get_deleted_objects([obj], request)
        own = str(section.model._meta.verbose_name_plural)
        return JsonResponse(
            {
                "also": [
                    {"label": str(label), "count": count - (str(label) == own)}
                    for label, count in counts.items()
                    if count - (str(label) == own) > 0
                ],
                "blocked": bool(missing or protected),
                "why": f"Your role can't delete the linked {', '.join(sorted(map(str, missing)))}."
                if missing
                else "Other records still depend on it.",
            }
        )
    response = section.delete_view(request, str(pk))
    if not isinstance(response, Saved):
        return JsonResponse({"detail": "Other records still depend on this, so it can't be deleted."}, status=400)
    return JsonResponse({"messages": request._messages})
