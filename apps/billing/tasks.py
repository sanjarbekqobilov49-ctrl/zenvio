import logging

from celery import shared_task
from django.db import close_old_connections
from django.utils import timezone

from apps.audit.models import BackgroundTaskRecord
from apps.core.services import notify

from .models import Subscription

logger = logging.getLogger("zenvio")


@shared_task
def expire_subscriptions():
    """Muddati o'tgan obunalarni yopadi va workspace egasini xabardor qiladi."""
    close_old_connections()
    record = BackgroundTaskRecord.objects.create(
        name="billing.expire_subscriptions",
        status=BackgroundTaskRecord.Status.RUNNING,
    )
    now = timezone.now()
    expired = list(
        Subscription.objects.select_related("workspace", "plan").filter(
            status__in=Subscription.ACTIVE_STATUSES,
            current_period_end__lt=now,
        )
    )
    for subscription in expired:
        subscription.status = Subscription.Status.EXPIRED
        subscription.save(update_fields=["status", "updated_at"])
        notify(
            workspace=subscription.workspace,
            title="Obuna muddati tugadi",
            body=(
                f"{subscription.plan.name} tarifi muddati tugadi. "
                "AI javoblari vaqtincha to'xtatildi, ma'lumotlar saqlanadi."
            ),
            kind="warning",
        )
    record.status = BackgroundTaskRecord.Status.SUCCESS
    record.detail = f"{len(expired)} ta obuna yopildi."
    record.save(update_fields=["status", "detail", "updated_at"])
    close_old_connections()
    return len(expired)
