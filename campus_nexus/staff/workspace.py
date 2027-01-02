"""
What the staff app shows around its pages: role, menu, colours and search.

Nothing here grants access. Navigation starts from the pages Django admin already
allows for the signed-in user, and search only queries models through their
ModelAdmin, so existing permissions and queryset scoping keep applying.
"""
import colorsys
import re
from functools import lru_cache

from django.contrib import admin
from django.urls import reverse

from campus_nexus.services.role_switches import is_on

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
CSS_COLOR_RE = re.compile(r"--cnx-(primary|accent):\s*(#[0-9a-fA-F]{6})")

ROLE_SUPERUSER = "superuser"
ROLE_DEAN = "dean"
ROLE_GUILD = "guild"
ROLE_ASSOCIATION = "association_admin"

ROLE_LABELS = {
    ROLE_SUPERUSER: "Superuser",
    ROLE_DEAN: "Dean",
    ROLE_GUILD: "Guild",
    ROLE_ASSOCIATION: "Association Admin",
}


def get_role(user):
    """Return the role whose dashboard the user sees, in the same order as the dashboard."""
    if not getattr(user, "is_authenticated", False):
        return None
    if user.is_superuser:
        return ROLE_SUPERUSER
    for role in (ROLE_DEAN, ROLE_GUILD, ROLE_ASSOCIATION):
        if getattr(user, role, None) is not None:
            return role
    return None


def get_association(user):
    """Return the association an Association Admin runs, or None for every other role."""
    if get_role(user) != ROLE_ASSOCIATION:
        return None
    return user.association_admin.association


# ---------------------------------------------------------------------
# Navigation
# ---------------------------------------------------------------------
# key -> (label, icon). Keys are "app.Model", or a named page in PAGES.
ITEMS = {
    "campus_nexus.Member": ("Members", "users"),
    "campus_nexus.Membership": ("Memberships", "id-card"),
    "campus_nexus.MembershipApplication": ("Applications", "inbox"),
    "campus_nexus.Association": ("Associations", "landmark"),
    "campus_nexus.AssociationAdmin": ("Association admins", "user-cog"),
    "campus_nexus.Cabinet": ("Cabinets", "briefcase"),
    "campus_nexus.CabinetMember": ("Cabinet members", "contact"),
    "campus_nexus.Faculty": ("Faculties", "graduation-cap"),
    "campus_nexus.Course": ("Courses", "book-open"),
    "campus_nexus.Payment": ("Payments", "wallet"),
    "campus_nexus.Charge": ("Charges", "receipt"),
    "campus_nexus.Expense": ("Expenses", "banknote"),
    "campus_nexus.Fee": ("Fees", "hand-coins"),
    "campus_nexus.Bill": ("Bills", "file-text"),
    "campus_nexus.BillMembership": ("Billed members", "list-checks"),
    "campus_nexus.BillableItem": ("Billable items", "tag"),
    "campus_nexus.AssociationPaymentInstruction": ("Payment instructions", "scroll-text"),
    "campus_nexus.Event": ("Events", "ticket"),
    "campus_nexus.EventRegistration": ("Event registrations", "list-checks"),
    "campus_nexus.Announcement": ("Announcements", "megaphone"),
    "campus_nexus.Feedback": ("Feedback", "message-square"),
    "campus_nexus.Notification": ("Notifications", "bell"),
    "campus_nexus.MemberNotificationPreference": ("Notification preferences", "sliders-horizontal"),
    "campus_nexus.GuildCabinet": ("Guild cabinets", "crown"),
    "campus_nexus.GuildExecutive": ("Guild executives", "badge-check"),
    "campus_nexus.Guild": ("Guild accounts", "crown"),
    "campus_nexus.Dean": ("Dean accounts", "user-cog"),
    "campus_nexus.AuditLog": ("Audit log", "history"),
    "auth.User": ("Users", "shield-check"),
    "auth.Group": ("Groups", "users"),
    "token_blacklist.OutstandingToken": ("Outstanding tokens", "key-round"),
    "token_blacklist.BlacklistedToken": ("Blocked tokens", "key-round"),
}

PAGES = {
    "page.billing": ("Billing report", "chart-pie", "billing", (ROLE_SUPERUSER, ROLE_ASSOCIATION)),
    "page.import_export": ("Import and export", "file-down", "import-export", None),
    "page.submit_feedback": ("Report a problem", "life-buoy", "report-a-problem", None),
    "page.calendar": ("Calendar", "calendar-days", "calendar", None),
    "page.settings": ("Settings", "settings", "settings", (ROLE_SUPERUSER,)),
}

_C = "campus_nexus."
_PEOPLE = ("People", [_C + "Member", _C + "Membership", _C + "MembershipApplication"], [])
_LIFE = (
    "Campus life",
    ["page.calendar", _C + "Event", _C + "Announcement", _C + "Feedback"],
    [_C + "EventRegistration", _C + "Notification", _C + "MemberNotificationPreference"],
)

# role -> [(group label, everyday items, items tucked under "More")]
NAVIGATION = {
    ROLE_SUPERUSER: [
        _PEOPLE,
        (
            "Associations",
            [_C + "Association", _C + "Cabinet", _C + "GuildCabinet"],
            [_C + "AssociationAdmin", _C + "CabinetMember", _C + "GuildExecutive", _C + "Faculty", _C + "Course"],
        ),
        (
            "Finance",
            [_C + "Payment", _C + "Charge", _C + "Expense", "page.billing"],
            [_C + "Fee", _C + "Bill", _C + "BillMembership", _C + "BillableItem", _C + "AssociationPaymentInstruction"],
        ),
        _LIFE,
        (
            "System",
            ["page.settings", "auth.User", "page.import_export", _C + "AuditLog"],
            [
                "auth.Group", _C + "Dean", _C + "Guild", "token_blacklist.OutstandingToken",
                "token_blacklist.BlacklistedToken", "page.submit_feedback",
            ],
        ),
    ],
    ROLE_DEAN: [
        (
            "Institution",
            [_C + "Association", _C + "Faculty", _C + "Cabinet", _C + "GuildCabinet"],
            [_C + "Course", _C + "CabinetMember", _C + "GuildExecutive", _C + "Fee"],
        ),
        _PEOPLE,
        _LIFE,
        ("Tools", ["page.import_export", "page.submit_feedback"], []),
    ],
    ROLE_GUILD: [
        (
            "Guild office",
            [_C + "GuildCabinet", _C + "GuildExecutive", _C + "Announcement", "page.calendar", _C + "Event", _C + "Feedback"],
            [_C + "EventRegistration"],
        ),
        ("Associations", [_C + "Association", _C + "Cabinet", _C + "Fee"], [_C + "CabinetMember"]),
        _PEOPLE,
        (
            "Academics and tools",
            [_C + "Faculty", _C + "Course", "page.import_export"],
            ["page.submit_feedback"],
        ),
    ],
    ROLE_ASSOCIATION: [
        ("Members", [_C + "Membership", _C + "MembershipApplication"], []),
        (
            "Finance",
            [_C + "Payment", _C + "Charge", _C + "Expense", _C + "Fee", "page.billing"],
            [_C + "AssociationPaymentInstruction"],
        ),
        (
            "Association",
            [_C + "Association", _C + "Cabinet", "page.import_export"],
            [_C + "CabinetMember", _C + "GuildCabinet", _C + "GuildExecutive", _C + "Faculty", _C + "Course"],
        ),
        (_LIFE[0], _LIFE[1], [_C + "EventRegistration", "page.submit_feedback"]),
    ],
}

# Wording that reads better for one role than the shared label.
ROLE_ITEM_LABELS = {
    (ROLE_ASSOCIATION, _C + "Association"): "My association",
    (ROLE_ASSOCIATION, _C + "Cabinet"): "Cabinet",
}


def section_url(model):
    """Where a section lives in the staff app."""
    return f"{reverse('staff:app')}{model._meta.model_name}/"


def item_label(request, model):
    key = f"{model._meta.app_label}.{model._meta.object_name}"
    label = ROLE_ITEM_LABELS.get((get_role(request.user), key)) or ITEMS.get(key, (None,))[0]
    return label or str(model._meta.verbose_name_plural).capitalize()


def available_models(request):
    """Map "app.Model" to (name, url) for every page this user may open."""
    available = {}
    for app in admin.site.get_app_list(request):
        for model in app["models"]:
            if model.get("admin_url") or model.get("add_url"):
                key = f"{app['app_label']}.{model['object_name']}"
                available[key] = (str(model["name"]), section_url(model["model"]))
    return available


def _pending_applications(request):
    from campus_nexus.models import MembershipApplication

    model_admin = admin.site._registry.get(MembershipApplication)
    if not model_admin or not model_admin.has_view_permission(request):
        return 0
    return model_admin.get_queryset(request).filter(
        status=MembershipApplication.STATUS_PENDING_APPROVAL
    ).count()


def build_navigation(request):
    """Return the grouped sidebar for the signed-in user's role."""
    role = get_role(request.user)
    available = available_models(request)
    used = set()

    def make(key):
        if key == _C + "Association" and role == ROLE_ASSOCIATION and key in available:
            # They run one association, so skip the list of all of them.
            label, icon = ITEMS[key]
            url = f"{available[key][1]}{get_association(request.user).pk}"
        elif key in PAGES:
            label, icon, path, roles = PAGES[key]
            if (roles and role not in roles) or not is_on(request, key):
                return None
            if key == "page.calendar" and _C + "Event" not in available:
                return None
            url = f"{reverse('staff:app')}{path}"
        elif key in available:
            name, url = available[key]
            label, icon = ITEMS.get(key, (name, "circle"))
        else:
            return None
        used.add(key)
        return {
            "label": ROLE_ITEM_LABELS.get((role, key), label),
            "icon": icon,
            "url": url,
            "badge": _pending_applications(request) if key == _C + "MembershipApplication" else 0,
        }

    groups = []
    for label, main_keys, more_keys in NAVIGATION.get(role, []):
        items = [item for item in map(make, main_keys) if item]
        more = [item for item in map(make, more_keys) if item]
        if items or more:
            groups.append({"label": label, "items": items, "more": more})

    # A page that is registered later must never silently disappear from the menu.
    leftovers = [make(key) for key in available if key not in used]
    if leftovers:
        groups.append({"label": "Other", "items": leftovers, "more": []})
    return groups


# ---------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------
CAMPUS_THEME = {
    "frame": "#070b3a",
    "field": "#141a52",
    "line": "#262c68",
    "muted": "#aab4e4",
    "accent": "#1b55e2",
    "accent-strong": "#1443b8",
    "soft": "#eaf0ff",
    "accent-dark": "#7fa1f0",
    "accent-strong-dark": "#a3bcf5",
    "soft-dark": "#242c42",
    "hi": "#16d9b0",
}
# The lightest large surface in dark mode (--wash in staff/src/styles.css).
DARK_SURFACE = "#1f222d"


def _rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _hex(rgb):
    return "#" + "".join(f"{round(max(0, min(1, c)) * 255):02x}" for c in rgb)


def _luminance(hex_color):
    channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in _rgb(hex_color)]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _saturation(hex_color):
    return colorsys.rgb_to_hls(*_rgb(hex_color))[2]


def contrast(first, second):
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _tone(hex_color, lightness, max_saturation=1.0):
    hue, _, saturation = colorsys.rgb_to_hls(*_rgb(hex_color))
    return _hex(colorsys.hls_to_rgb(hue, lightness, min(saturation, max_saturation)))


def _until_readable(hex_color, background, step, minimum=4.6):
    """Nudge lightness until text in this colour pair meets WCAG AA."""
    lightness = colorsys.rgb_to_hls(*_rgb(hex_color))[1]
    color = hex_color
    while contrast(color, background) < minimum and (lightness > 0 if step < 0 else lightness < 1):
        lightness = max(0, min(1, lightness + step))
        color = _tone(hex_color, lightness)
    return color


def build_theme(primary, secondary=None):
    """Build the admin palette from logo colours, keeping every text pair readable."""
    if not HEX_RE.match(primary or ""):
        return dict(CAMPUS_THEME)
    secondary = secondary if HEX_RE.match(secondary or "") else primary
    # A pale main colour, such as gold, turns muddy when darkened for the frame.
    # Let the deeper colour be the frame and the pale one the highlight.
    if _luminance(primary) > 0.3 and _luminance(secondary) < _luminance(primary) and _saturation(secondary) > 0.2:
        primary, secondary = secondary, primary
    frame = _until_readable(_tone(primary, 0.135, 0.7), "#ffffff", -0.01, 12)
    accent = _until_readable(primary, "#ffffff", -0.02, 5)
    accent_dark = _until_readable(primary, DARK_SURFACE, 0.02, 6)
    return {
        "frame": frame,
        "field": _tone(primary, 0.2, 0.6),
        "line": _tone(primary, 0.27, 0.5),
        "muted": _until_readable(_tone(primary, 0.8, 0.45), _tone(primary, 0.2, 0.6), 0.02),
        "accent": accent,
        "accent-strong": _until_readable(accent, "#ffffff", -0.02, 7),
        "soft": _tone(primary, 0.96, 0.6),
        "accent-dark": accent_dark,
        "accent-strong-dark": _until_readable(accent_dark, DARK_SURFACE, 0.02, 8),
        "soft-dark": _tone(primary, 0.17, 0.3),
        "hi": _until_readable(secondary, frame, 0.02, 7),
    }


@lru_cache(maxsize=256)
def _colors_from_theme_file(name, _version):
    """Older themes stored their colours only in the generated stylesheet."""
    from django.core.files.storage import default_storage

    try:
        with default_storage.open(name) as handle:
            found = dict(CSS_COLOR_RE.findall(handle.read().decode("utf-8", "ignore")))
    except OSError:
        return "", ""
    return found.get("primary", ""), found.get("accent", "")


def get_theme(user):
    association = get_association(user)
    if association is None:
        return dict(CAMPUS_THEME)
    primary, secondary = association.theme_primary_color, association.theme_secondary_color
    if not primary and association.theme_css_file:
        primary, secondary = _colors_from_theme_file(association.theme_css_file.name, association.theme_version)
    return build_theme(primary, secondary)


# ---------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------
# Charges are left out: opening that list bills any missing subscriptions, which
# typing in a search box should never do.
SEARCH_MODELS = [
    _C + "Member", _C + "Membership", _C + "MembershipApplication", _C + "Association", _C + "Payment",
    _C + "Expense", _C + "Event", _C + "Announcement", _C + "Cabinet", "auth.User",
]
SEARCH_LIMIT = 5


def search_everything(request, query):
    """Search each model the user may view, through that model's own admin."""
    registry = {f"{m._meta.app_label}.{m._meta.object_name}": (m, a) for m, a in admin.site._registry.items()}
    results = []
    for key in SEARCH_MODELS:
        model, model_admin = registry.get(key, (None, None))
        if model is None or not model_admin.has_view_permission(request):
            continue
        if not model_admin.get_search_fields(request):
            continue
        queryset, duplicates = model_admin.get_search_results(request, model_admin.get_queryset(request), query)
        if duplicates:
            queryset = queryset.distinct()
        found = list(queryset[:SEARCH_LIMIT + 1])
        if not found:
            continue
        base = section_url(model)
        label, icon = ITEMS[key]
        results.append(
            {
                "label": label,
                "icon": icon,
                "items": [
                    {"text": str(obj), "url": f"{base}{obj.pk}"}
                    for obj in found[:SEARCH_LIMIT]
                ],
                "has_more": len(found) > SEARCH_LIMIT,
                "list_url": base,
            }
        )
    return results
