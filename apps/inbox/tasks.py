import logging

from celery import shared_task
from django.db import close_old_connections

from apps.audit.models import BackgroundTaskRecord
from apps.automation.services import apply_rules

from .models import Conversation, Message

logger = logging.getLogger("zenvio")

MAX_RETRIES = 2


@shared_task
def deliver_message_task(message_id):
    """Chiquvchi xabarni kanal API orqali fon rejimida yuboradi."""
    close_old_connections()
    record = BackgroundTaskRecord.objects.create(
        name="inbox.deliver_message",
        status=BackgroundTaskRecord.Status.RUNNING,
        detail=f"message={message_id}",
    )
    try:
        from .services import deliver_message

        message = Message.objects.select_related(
            "conversation__channel", "conversation__contact"
        ).get(pk=message_id)
        deliver_message(message)
        record.status = (
            BackgroundTaskRecord.Status.SUCCESS
            if message.status != Message.Status.FAILED
            else BackgroundTaskRecord.Status.FAILED
        )
        record.detail = message.error or f"status={message.status}"
        record.save(update_fields=["status", "detail", "updated_at"])
    except Message.DoesNotExist:
        record.status = BackgroundTaskRecord.Status.FAILED
        record.detail = "Xabar topilmadi."
        record.save(update_fields=["status", "detail", "updated_at"])
    except Exception as exc:  # noqa: BLE001
        logger.exception("Xabarni yuborishda xatolik")
        record.status = BackgroundTaskRecord.Status.FAILED
        record.detail = str(exc)[:500]
        record.save(update_fields=["status", "detail", "updated_at"])
    finally:
        close_old_connections()


@shared_task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=15)
def process_incoming_message(self, conversation_id, message_id, is_new=False):
    """Kiruvchi xabar uchun avtomatlashtirish va AI javobini fon rejimida bajaradi."""
    close_old_connections()
    record = BackgroundTaskRecord.objects.create(
        name="inbox.process_incoming_message",
        status=BackgroundTaskRecord.Status.RUNNING,
        detail=f"conversation={conversation_id} message={message_id}",
    )
    try:
        conversation = Conversation.objects.select_related(
            "workspace", "channel", "contact"
        ).get(pk=conversation_id)
        if not conversation.workspace.is_active:
            record.status = BackgroundTaskRecord.Status.SUCCESS
            record.detail = "Ish maydoni bloklangan; xabar qayta ishlanmadi."
            record.save(update_fields=["status", "detail", "updated_at"])
            return
        message = Message.objects.get(pk=message_id, conversation=conversation)

        apply_rules(conversation, message, is_new)
        conversation.refresh_from_db()

        already_answered = Message.objects.filter(
            conversation=conversation,
            direction=Message.Direction.OUTBOUND,
            created_at__gte=message.created_at,
        ).exists()
        if already_answered:
            detail = "Avtomatik xabar yuborilgani uchun AI javobi o'tkazildi."
        elif not (message.body or "").strip():
            detail = "Matnsiz xabar uchun AI javobi o'tkazildi."
        else:
            from apps.ai.services import handle_incoming_ai

            handle_incoming_ai(conversation, message.body)
            detail = "AI javobi qayta ishlandi."

        record.status = BackgroundTaskRecord.Status.SUCCESS
        record.detail = detail
        record.save(update_fields=["status", "detail", "updated_at"])
    except (Conversation.DoesNotExist, Message.DoesNotExist):
        record.status = BackgroundTaskRecord.Status.FAILED
        record.detail = "Suhbat yoki xabar topilmadi."
        record.save(update_fields=["status", "detail", "updated_at"])
        return
    except Exception as exc:  # noqa: BLE001
        logger.exception("Kiruvchi xabarni qayta ishlashda xatolik")
        record.status = BackgroundTaskRecord.Status.FAILED
        record.detail = str(exc)[:500]
        record.save(update_fields=["status", "detail", "updated_at"])
        if self.request.retries < MAX_RETRIES:
            raise self.retry(exc=exc)
    finally:
        close_old_connections()
