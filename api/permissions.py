from rest_framework.permissions import BasePermission


class IsAuthenticatedSessionUser(BasePermission):
    """Require Django session authentication for private XPense API views."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)
