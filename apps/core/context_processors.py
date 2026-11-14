from django.conf import settings


def company_context(request):
    return {
        "COMPANY_NAME": settings.COMPANY_NAME,
        "COMPANY_ADDRESS": settings.COMPANY_ADDRESS,
        "SUPPORT_EMAIL": settings.SUPPORT_EMAIL,
        "SUPPORT_PHONE": settings.SUPPORT_PHONE,
        "SUPPORT_TELEGRAM": settings.SUPPORT_TELEGRAM,
        "SUPPORT_TELEGRAM_URL": _telegram_url(settings.SUPPORT_TELEGRAM),
        "PAYMENT_CARD_NUMBER": settings.PAYMENT_CARD_NUMBER,
        "PAYMENT_CARD_HOLDER": settings.PAYMENT_CARD_HOLDER,
    }


def _telegram_url(value):
    """'@user', 't.me/user' yoki to'liq havoladan https://t.me/user yasaydi."""
    value = (value or "").strip()
    if not value:
        return ""
    if value.startswith(("http://", "https://")):
        return value
    value = value.removeprefix("t.me/").removeprefix("@")
    return f"https://t.me/{value}"


def workspace_context(request):
    workspace = getattr(request, "workspace", None)
    membership = getattr(request, "membership", None)
    context = {
        "current_workspace": workspace,
        "current_membership": membership,
        "is_platform_admin": bool(
            getattr(request, "user", None) and request.user.is_authenticated and request.user.is_superuser
        ),
        "ai_assistant_name": "Zenvio AI",
        "user_workspaces": [],
        "unread_notifications": 0,
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        from apps.workspaces.models import WorkspaceMembership

        context["user_workspaces"] = list(
            WorkspaceMembership.objects.filter(
                user=user, is_active=True, workspace__is_active=True
            ).select_related("workspace")
        )
        if workspace is not None:
            from django.db.models import Q

            from apps.notifications.models import Notification

            context["unread_notifications"] = Notification.objects.filter(
                workspace=workspace, is_read=False
            ).filter(Q(user=user) | Q(user__isnull=True)).count()
    if workspace is not None:
        ai_settings = getattr(workspace, "ai_settings", None)
        if ai_settings is not None and ai_settings.assistant_name:
            context["ai_assistant_name"] = ai_settings.assistant_name
    return context
