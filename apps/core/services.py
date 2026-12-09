import logging
import uuid

from django.conf import settings

logger = logging.getLogger("zenvio")


def parse_uuid(value):
    """Matnni UUID ga aylantiradi; noto'g'ri qiymat uchun None qaytaradi.

    URL/forma parametrlaridagi buzuq ID'lar ORM'da ValidationError (500)
    keltirib chiqarmasligi uchun ishlatiladi.
    """
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def client_ip(request):
    if getattr(settings, "TRUST_X_FORWARDED_FOR", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def audit_log(*, workspace=None, actor=None, action, obj=None, success=True,
              message="", request=None):
    from apps.audit.models import AuditLog

    try:
        return AuditLog.objects.create(
            workspace=workspace,
            actor=actor if getattr(actor, "is_authenticated", False) else None,
            action=action,
            object_type=obj.__class__.__name__ if obj is not None else "",
            object_id=str(getattr(obj, "pk", "") or ""),
            success=success,
            message=(message or "")[:500],
            ip_address=client_ip(request) if request is not None else None,
        )
    except Exception:  # audit hech qachon asosiy amalni to'xtatmasligi kerak
        logger.exception("Audit yozuvini saqlashda xatolik: %s", action)
        return None


def notify(*, workspace, title, body="", kind="info", user=None):
    from apps.notifications.models import Notification

    return Notification.objects.create(
        workspace=workspace, user=user, title=title, body=body, kind=kind
    )


def notify_once(*, workspace, title, body="", kind="info", user=None, cooldown_hours=24):
    from datetime import timedelta

    from django.utils import timezone

    from apps.notifications.models import Notification

    since = timezone.now() - timedelta(hours=cooldown_hours)
    exists = Notification.objects.filter(
        workspace=workspace, user=user, title=title, created_at__gte=since
    ).exists()
    if exists:
        return None
    return notify(workspace=workspace, title=title, body=body, kind=kind, user=user)
