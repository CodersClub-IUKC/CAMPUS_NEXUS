"""
Switches that take away something a staff role can normally do.

The rules in admin.py decide what a role may do. A switch can only narrow that, so
turning one on again gives back the usual access and never more. Superusers have no
switches, which also means nobody can lock themselves out of the settings.

`enforce` wraps every ModelAdmin, so the classic admin and the staff app both obey.
"""
from functools import wraps
from types import SimpleNamespace

from django.contrib import admin

ACTIONS = ("view", "add", "change", "delete")
ROLES = ("dean", "guild", "association_admin")

# Pages that aren't a list of records. They can only be seen or not seen.
MONEY = "page.money"
BILLING = "page.billing"
IMPORT_EXPORT = "page.import_export"
PAGES = {
    MONEY: ("Money totals on the dashboard", ("dean", "association_admin")),
    BILLING: ("Billing report", ("association_admin",)),
    IMPORT_EXPORT: ("Import and export", ROLES),
}


def role_of(user):
    if user.is_superuser:
        return None
    return next((role for role in ROLES if getattr(user, role, None) is not None), None)


def section_key(model):
    return model._meta.label_lower


def _switched_off(request):
    """The role's switches, read once per request."""
    request = getattr(request, "_request", request)  # DRF wraps the real one.
    found = getattr(request, "_role_switches", None)
    if found is None:
        from campus_nexus.models import RoleSwitch

        role = role_of(request.user)
        found = frozenset(RoleSwitch.objects.filter(role=role).values_list("section", "action")) if role else frozenset()
        request._role_switches = found
    return found


def is_on(request, section, action="view"):
    """False when a superuser has turned this off for the signed-in person's role."""
    if not getattr(request.user, "is_authenticated", False) or request.user.is_superuser:
        return True
    section = section if isinstance(section, str) else section_key(section)
    off = _switched_off(request)
    return (section, "view") not in off and (section, action) not in off


def _guard(cls, method, model, action):
    original = getattr(cls, method)

    @wraps(original)
    def guarded(self, request, *args, **kwargs):
        allowed = original(self, request, *args, **kwargs)
        return allowed and is_on(request, model, action)

    setattr(cls, method, guarded)


def _guard_actions(cls, model):
    original = cls.get_actions

    @wraps(original)
    def guarded(self, request):
        # Bulk actions change records, apart from deleting, which has its own switch.
        actions = original(self, request)
        if is_on(request, model, "change"):
            return actions
        return {name: action for name, action in actions.items() if name == "delete_selected"}

    cls.get_actions = guarded


def enforce(site=admin.site):
    for model, model_admin in site._registry.items():
        for cls, guarded_model in [(type(model_admin), model)] + [(inline, inline.model) for inline in model_admin.inlines]:
            if "_has_role_switches" in cls.__dict__:
                continue
            for action in ACTIONS:
                _guard(cls, f"has_{action}_permission", guarded_model, action)
            if cls is type(model_admin):
                _guard(cls, "has_module_permission", guarded_model, "view")
                _guard_actions(cls, guarded_model)
            cls._has_role_switches = True


def _stand_in(role):
    """A request from nobody in particular who holds this role, for asking admin.py what the role may do."""
    user = SimpleNamespace(
        is_superuser=False, is_staff=True, is_active=True, is_authenticated=True, pk=None, id=None,
        has_perm=lambda *_args: False, has_module_perms=lambda *_args: False,
    )
    setattr(user, role, SimpleNamespace(association_id=None, association=None))
    return SimpleNamespace(user=user, path_info="/", GET={}, POST={}, method="GET", _role_switches=frozenset())


# Belongs to nobody in particular, like the stand-in, so "is this record theirs?" comes out as yes.
_NOBODYS = SimpleNamespace(association_id=None, association=None)
_RECORD = SimpleNamespace(
    pk=None, id=None, association_id=None, association=None, posted_by_id=None, posted_by=None, created_by_id=None,
    membership=_NOBODYS, event=_NOBODYS, cabinet=_NOBODYS, bill=_NOBODYS, charge=_NOBODYS,
)


def _may(model_admin, request, action):
    allowed = getattr(model_admin, f"has_{action}_permission")
    if action in ("change", "delete"):
        # Some rules only say what they mean once they are asked about a record.
        try:
            return bool(allowed(request, _RECORD))
        except AttributeError:
            pass
    return bool(allowed(request))


def usual_access(role, site=admin.site):
    """{section: (actions)} the role has when every switch is on."""
    request = _stand_in(role)
    usual = {}
    for model, model_admin in site._registry.items():
        actions = tuple(a for a in ACTIONS if _may(model_admin, request, a))
        if "view" in actions:
            usual[section_key(model)] = actions
    for key, (_label, roles) in PAGES.items():
        if role in roles:
            usual[key] = ("view",)
    return usual
