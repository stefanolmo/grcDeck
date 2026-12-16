from rest_framework.permissions import BasePermission


class IsAdminRole(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_admin)


class HasResourcePermission(BasePermission):
    """La view dichiara ``resource`` e (opzionale) ``action_map``; vedi ``apps.accounts.rbac``."""

    def has_permission(self, request, view):
        u = request.user
        if not (u and u.is_authenticated):
            return False
        action = view.required_action(request) if hasattr(view, "required_action") else "view"
        return u.can(view.resource, action)
