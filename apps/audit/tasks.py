import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from .models import WebhookEvent

logger = logging.getLogger("zenvio")


@shared_task
def cleanup_webhook_payloads():
    """Eski webhook payload'laridagi shaxsiy ma'lumotlarni o'chiradi."""
    close_old_connections()
    cutoff = timezone.now() - timedelta(
        days=max(1, settings.WEBHOOK_PAYLOAD_RETENTION_DAYS)
    )
    queryset = WebhookEvent.objects.filter(created_at__lt=cutoff)
    count = queryset.update(payload={})
    logger.info("Eski webhook payload'lari tozalandi: %s", count)
    close_old_connections()
    return count
