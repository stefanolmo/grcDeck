from rest_framework.permissions import BasePermission

from .modules import role_at_least


class IsAdminRole(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_admin)


class HasMinRole(BasePermission):
    """Imposta ``min_role = "manager"`` sulla view per richiedere almeno quel ruolo."""

    def has_permission(self, request, view):
        u = request.user
        if not (u and u.is_authenticated):
            return False
        return u.is_admin or role_at_least(u.role, getattr(view, "min_role", "viewer"))
