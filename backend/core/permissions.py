from rest_framework.permissions import BasePermission, SAFE_METHODS

from .models import User


class IsAdministrator(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(user.is_authenticated and user.is_active and
                    (user.role == User.Role.ADMINISTRATOR or user.is_superuser))


class ReportAccess(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS or view.action in ('confirm', 'solve', 'flag'):
            return True
        return obj.author_id == request.user.pk
