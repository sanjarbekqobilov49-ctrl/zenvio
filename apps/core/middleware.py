from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse

APP_PREFIX = "/app/"
API_PREFIX = "/api/"
EXEMPT_PREFIXES = ("/app/workspace/onboarding/", "/app/switch/")


class HealthCheckMiddleware:
    """Docker healthcheck uchun /health/ — ALLOWED_HOSTS va SSL tekshiruvidan oldin javob beradi."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/health/":
            return HttpResponse("ok", content_type="text/plain")
        return self.get_response(request)


class WorkspaceMiddleware:
    """Faol workspace'ni aniqlaydi va nofaol workspace'larni bloklaydi."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.workspace = None
        request.membership = None
        request.workspace_blocked = False

        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            from apps.workspaces.models import WorkspaceMembership

            memberships = list(
                WorkspaceMembership.objects.select_related("workspace").filter(
                    user=user, is_active=True
                )
            )
            active_memberships = [
                membership
                for membership in memberships
                if membership.workspace.is_active
            ]

            workspace_id = request.session.get("workspace_id")
            membership = None
            if workspace_id:
                membership = next(
                    (
                        item
                        for item in active_memberships
                        if str(item.workspace_id) == str(workspace_id)
                    ),
                    None,
                )
                selected_is_disabled = any(
                    str(item.workspace_id) == str(workspace_id)
                    for item in memberships
                    if not item.workspace.is_active
                )
                if membership is None and selected_is_disabled:
                    request.session.pop("workspace_id", None)

            if membership is None and active_memberships:
                membership = sorted(
                    active_memberships, key=lambda item: item.created_at
                )[0]
            if membership is not None:
                request.membership = membership
                request.workspace = membership.workspace
                request.session["workspace_id"] = str(membership.workspace_id)
            elif memberships:
                request.workspace_blocked = True

        if request.path.startswith(APP_PREFIX) and not any(
            request.path.startswith(prefix) for prefix in EXEMPT_PREFIXES
        ):
            if not request.user.is_authenticated:
                login_url = reverse("accounts:login")
                return redirect(f"{login_url}?next={request.path}")
            if request.workspace_blocked:
                raise PermissionDenied(
                    "Ish maydoni platforma administratori tomonidan bloklangan."
                )
            if request.membership is None:
                return redirect("workspaces:onboarding")

        if request.path.startswith(API_PREFIX) and request.workspace_blocked:
            return JsonResponse(
                {"detail": "Ish maydoni bloklangan."}, status=403
            )

        return self.get_response(request)
