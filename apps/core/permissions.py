from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

ROLE_OWNER = "owner"
ROLE_ADMIN = "admin"
ROLE_MANAGER = "manager"
ROLE_OPERATOR = "operator"
ROLE_VIEWER = "viewer"

MANAGEMENT_ROLES = (ROLE_OWNER, ROLE_ADMIN)
OPERATION_ROLES = (ROLE_OWNER, ROLE_ADMIN, ROLE_MANAGER, ROLE_OPERATOR)
ALL_ROLES = (ROLE_OWNER, ROLE_ADMIN, ROLE_MANAGER, ROLE_OPERATOR, ROLE_VIEWER)


def role_required(*roles):
    """Workspace a'zoligini va rolini server tomonda tekshiradi."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("accounts:login")
            membership = getattr(request, "membership", None)
            if membership is None:
                return redirect("workspaces:onboarding")
            if roles and membership.role not in roles:
                raise PermissionDenied("Bu amal uchun sizda ruxsat yo'q.")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def can_manage(membership):
    return membership is not None and membership.role in MANAGEMENT_ROLES


def can_operate(membership):
    return membership is not None and membership.role in OPERATION_ROLES
