"""Payment-management privacy rules shared by the legacy API views."""

from rest_framework.permissions import BasePermission


class CanManagePayments(BasePermission):
    message = "Payments may only be managed by superusers or their association administrator."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        # Match PaymentAdmin's privacy rules, including its guild/dean exclusion.
        if hasattr(user, "dean") or hasattr(user, "guild"):
            return False
        return user.is_superuser or hasattr(user, "association_admin")


def payment_management_association(user):
    """None denotes a permitted superuser's global scope."""
    if user.is_superuser:
        return None
    return user.association_admin.association_id
