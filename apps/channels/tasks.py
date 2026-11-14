import logging
from datetime import timedelta

from celery import shared_task
from django.db import close_old_connections
from django.utils import timezone

from apps.audit.models import BackgroundTaskRecord

logger = logging.getLogger("zenvio")


@shared_task
def refresh_instagram_tokens():
    """Muddati yaqinlashgan Instagram tokenlarini yangilaydi."""
    from .models import ChannelConnection
    from .services import fetch_instagram_accounts, get_long_lived_token, sanitize_channel_error

    close_old_connections()
    record = BackgroundTaskRecord.objects.create(
        name="channels.refresh_instagram_tokens",
        status=BackgroundTaskRecord.Status.RUNNING,
    )
    soon = timezone.now() + timedelta(days=7)
    channels = ChannelConnection.objects.filter(
        kind=ChannelConnection.Kind.INSTAGRAM,
        status=ChannelConnection.Status.CONNECTED,
    ).exclude(refresh_token="")
    refreshed = 0
    failed = 0
    for channel in channels:
        if channel.token_expires_at and channel.token_expires_at > soon:
            continue
        try:
            user_token, expires_at = get_long_lived_token(channel.get_refresh_token())
            accounts = fetch_instagram_accounts(user_token)
            account = next(
                (
                    item
                    for item in accounts
                    if item["instagram_id"] == channel.external_id
                ),
                None,
            )
            if account is None:
                raise RuntimeError("Instagram akkaunti sahifalar ro'yxatida topilmadi.")
            channel.set_token(account["page_token"])
            channel.set_refresh_token(user_token)
            channel.token_expires_at = expires_at
            channel.last_error = ""
            channel.save(
                update_fields=[
                    "access_token",
                    "refresh_token",
                    "token_expires_at",
                    "last_error",
                    "updated_at",
                ]
            )
            refreshed += 1
        except Exception as exc:  # noqa: BLE001
            failed += 1
            logger.exception("Instagram tokenini yangilashda xatolik")
            channel.last_error = sanitize_channel_error(exc, channel.get_token())[:500]
            channel.save(update_fields=["last_error", "updated_at"])

    record.status = (
        BackgroundTaskRecord.Status.SUCCESS
        if not failed
        else BackgroundTaskRecord.Status.FAILED
    )
    record.detail = f"{refreshed} ta token yangilandi, {failed} ta xatolik."
    record.save(update_fields=["status", "detail", "updated_at"])
    close_old_connections()
    return refreshed
