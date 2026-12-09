import logging
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.channels.services import send_channel_message
from apps.core.services import audit_log, notify

from .models import Conversation, InternalNote, Message

logger = logging.getLogger("zenvio")


def deliver_message(message):
    conversation = message.conversation
    channel = conversation.channel
    if not conversation.workspace.is_active:
        message.status = Message.Status.FAILED
        message.error = "Ish maydoni bloklangan."
        message.save(update_fields=["status", "error"])
        return message
    chat_id = conversation.external_thread_id
    if not chat_id and conversation.contact is not None:
        chat_id = conversation.contact.telegram_id or conversation.contact.instagram_id
    if not chat_id:
        message.status = Message.Status.FAILED
        message.error = "Tashqi suhbat identifikatori topilmadi."
        message.save(update_fields=["status", "error"])
        return message

    result = send_channel_message(channel, chat_id, message.body)
    if result["ok"]:
        message.status = (
            Message.Status.SIMULATED if result["simulated"] else Message.Status.SENT
        )
        if result["external_id"]:
            message.external_id = result["external_id"]
        try:
            from apps.usage.models import UsageRecord

            UsageRecord.objects.get_or_create(
                workspace=conversation.workspace,
                kind=UsageRecord.Kind.OUTBOUND_MESSAGE,
                provider=f"message:{message.pk}",
                defaults={
                    "quantity": 1,
                    "conversation": conversation,
                },
            )
        except Exception:  # noqa: BLE001
            logger.exception("Usage yozishda xatolik")
    else:
        message.status = Message.Status.FAILED
        message.error = result["error"]
    message.save(update_fields=["status", "external_id", "error"])
    if not result["ok"]:
        notify(
            workspace=conversation.workspace,
            title="Xabar yuborilmadi",
            body=f"{channel.name}: {result['error'][:200]}",
            kind="error",
        )
    return message


def create_outbound_message(conversation, author_type, body, author_user=None):
    message = Message.objects.create(
        conversation=conversation,
        direction=Message.Direction.OUTBOUND,
        author_type=author_type,
        author_user=author_user,
        body=body,
        status=Message.Status.QUEUED,
    )
    from .tasks import deliver_message_task

    try:
        deliver_message_task.delay(str(message.pk))
    except Exception:  # noqa: BLE001
        logger.exception("Navbatga qo'yishda xatolik, xabar sinxron yuboriladi")
        deliver_message(message)
    # Sinxron (eager) rejimda vazifa xabarni boshqa obyekt orqali yangilaydi;
    # chaqiruvchi (masalan, operator javobi sahifasi) haqiqiy holatni ko'rishi
    # uchun qiymatlarni bazadan qayta o'qiymiz.
    message.refresh_from_db(fields=["status", "external_id", "error"])
    conversation.last_message_at = timezone.now()
    conversation.save(update_fields=["last_message_at", "updated_at"])
    return message


def send_operator_message(conversation, user, body):
    conversation.take_by_operator(user)
    message = create_outbound_message(
        conversation, Message.AuthorType.OPERATOR, body, author_user=user
    )
    audit_log(
        workspace=conversation.workspace,
        actor=user,
        action="inbox.operator_message",
        obj=conversation,
        message=f"Xabar holati: {message.status}",
    )
    return message


def ingest_incoming_message(
    *,
    channel,
    event_id,
    external_thread_id,
    external_message_id,
    sender,
    text,
    media_type="",
    media_url="",
    media_file_id="",
    raw=None,
    edited=False,
):
    """Webhook xabarini idempotent tarzda qabul qiladi."""
    from apps.audit.models import WebhookEvent
    from apps.contacts.models import Contact

    with transaction.atomic():
        event, created = WebhookEvent.objects.get_or_create(
            provider=channel.kind,
            event_id=event_id,
            defaults={"payload": raw or {}, "status": WebhookEvent.Status.RECEIVED},
        )
        if not created:
            logger.info("Takroriy webhook o'tkazib yuborildi: %s", event_id)
            return {"duplicate": True, "conversation": None, "message": None}

        contact = Contact.find_or_create_for_channel(channel.workspace, channel, sender)
        conversation = Conversation.objects.filter(
            channel=channel, external_thread_id=str(external_thread_id)
        ).first()
        is_new = conversation is None
        if conversation is None:
            conversation = Conversation.objects.create(
                workspace=channel.workspace,
                channel=channel,
                contact=contact,
                external_thread_id=str(external_thread_id),
                status=Conversation.Status.OPEN,
                unread_count=0,
            )

        if edited:
            existing = Message.objects.filter(
                conversation=conversation, external_id=str(external_message_id)
            ).first()
            if existing is not None:
                existing.body = text or existing.body
                existing.save(update_fields=["body"])
                event.status = WebhookEvent.Status.PROCESSED
                event.processed_at = timezone.now()
                event.save(update_fields=["status", "processed_at"])
                return {
                    "duplicate": True,
                    "conversation": conversation,
                    "message": existing,
                    "is_new": False,
                    "contact": contact,
                    "edited": True,
                }

        try:
            with transaction.atomic():
                message = Message.objects.create(
                    conversation=conversation,
                    direction=Message.Direction.INBOUND,
                    author_type=Message.AuthorType.CONTACT,
                    body=text or "",
                    media_type=media_type or "",
                    media_url=media_url or "",
                    media_file_id=media_file_id or "",
                    external_id=str(external_message_id),
                )
        except IntegrityError:
            event.status = WebhookEvent.Status.IGNORED
            event.detail = "Takroriy xabar identifikatori"
            event.processed_at = timezone.now()
            event.save(update_fields=["status", "detail", "processed_at"])
            return {"duplicate": True, "conversation": conversation, "message": None}

        conversation.last_message_at = timezone.now()
        conversation.unread_count += 1
        if conversation.status == Conversation.Status.CLOSED:
            conversation.status = Conversation.Status.OPEN
        conversation.save(
            update_fields=["last_message_at", "unread_count", "status", "updated_at"]
        )
        event.status = WebhookEvent.Status.PROCESSED
        event.processed_at = timezone.now()
        event.save(update_fields=["status", "processed_at"])

    return {
        "duplicate": False,
        "conversation": conversation,
        "message": message,
        "is_new": is_new,
        "contact": contact,
    }


def handoff_to_operator(conversation, reason=""):
    from apps.workspaces.models import WorkspaceMembership

    conversation.ai_mode = Conversation.AiMode.HUMAN
    conversation.status = Conversation.Status.PENDING
    if conversation.assigned_to_id is None:
        manager = (
            WorkspaceMembership.objects.filter(
                workspace=conversation.workspace,
                is_active=True,
                role__in=[
                    WorkspaceMembership.Role.OPERATOR,
                    WorkspaceMembership.Role.MANAGER,
                    WorkspaceMembership.Role.ADMIN,
                    WorkspaceMembership.Role.OWNER,
                ],
            )
            .select_related("user")
            .first()
        )
        if manager is not None:
            conversation.assigned_to = manager.user
    conversation.save(
        update_fields=["ai_mode", "status", "assigned_to", "updated_at"]
    )
    if reason:
        InternalNote.objects.create(
            conversation=conversation,
            author=None,
            body=f"AI operatorga topshirdi: {reason}",
        )
    notify(
        workspace=conversation.workspace,
        title="Suhbat operatorga topshirildi",
        body=reason or "AI javob bera olmadi.",
        kind="warning",
    )
    return conversation
