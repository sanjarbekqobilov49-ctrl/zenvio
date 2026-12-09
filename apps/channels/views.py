import base64
import hashlib
import hmac
import json
import logging
import secrets

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apps.billing.services import enforce_channel_limit
from apps.core.permissions import role_required
from apps.core.services import audit_log
from apps.inbox.services import ingest_incoming_message
from apps.workspaces.models import WorkspaceMembership

from .models import ChannelConnection, MetaDeletionRequest
from .services import (
    delete_telegram_webhook,
    exchange_instagram_code,
    fetch_instagram_accounts,
    get_long_lived_token,
    get_meta_user_id,
    instagram_oauth_url,
    revoke_instagram_access,
    sanitize_channel_error,
    set_telegram_webhook,
    telegram_call,
    validate_instagram_token,
    validate_telegram_token,
)

logger = logging.getLogger("zenvio")


@role_required()
def integrations(request):
    channels = request.workspace.channels.all()
    return render(
        request,
        "app/integrations.html",
        {
            "channels": channels,
            "telegram_webhook_path": "channels_webhooks:telegram_webhook",
            "can_manage": request.membership.is_manager,
        },
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def connect_telegram(request):
    workspace = request.workspace
    token = (request.POST.get("token") or "").strip()
    name = (request.POST.get("name") or "").strip()

    allowed, reason = enforce_channel_limit(workspace)
    if not allowed:
        messages.error(request, reason)
        return redirect("channels:integrations")

    if not token:
        messages.error(request, "Bot tokenini kiriting.")
        return redirect("channels:integrations")

    ok, bot = validate_telegram_token(token)
    if not ok:
        messages.error(request, f"Token tekshiruvdan o'tmadi: {bot}")
        return redirect("channels:integrations")

    external_id = str(bot.get("id", ""))
    channel = workspace.channels.filter(kind=ChannelConnection.Kind.TELEGRAM, external_id=external_id).first()
    if channel is None:
        channel = ChannelConnection(
            workspace=workspace,
            kind=ChannelConnection.Kind.TELEGRAM,
            external_id=external_id,
        )
    channel.name = name or bot.get("first_name") or bot.get("username") or "Telegram bot"
    channel.username = bot.get("username", "")
    channel.set_token(token)
    channel.webhook_secret = channel.webhook_secret or secrets.token_hex(24)
    channel.status = ChannelConnection.Status.CONNECTED
    channel.last_error = ""
    channel.save()

    try:
        set_telegram_webhook(token, channel.webhook_url, channel.webhook_secret)
        messages.success(request, "Telegram bot ulandi va webhook o'rnatildi.")
    except Exception as exc:  # noqa: BLE001
        channel.status = ChannelConnection.Status.ERROR
        error = sanitize_channel_error(exc, channel.get_token())
        channel.last_error = error[:500]
        channel.save(update_fields=["status", "last_error", "updated_at"])
        messages.warning(
            request,
            f"Bot tokeni saqlandi, lekin webhook o'rnatilmadi: {error}",
        )

    audit_log(
        workspace=workspace,
        actor=request.user,
        action="channel.connect_telegram",
        obj=channel,
        message=f"@{channel.username}",
        request=request,
    )
    return redirect("channels:integrations")


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def connect_instagram(request):
    workspace = request.workspace
    token = (request.POST.get("token") or "").strip()
    external_id = (request.POST.get("external_id") or "").strip()
    username = (request.POST.get("username") or "").strip()

    allowed, reason = enforce_channel_limit(workspace)
    if not allowed:
        messages.error(request, reason)
        return redirect("channels:integrations")

    if not token or not external_id:
        messages.error(request, "Access token va Instagram akkaunt ID majburiy.")
        return redirect("channels:integrations")

    channel = workspace.channels.filter(
        kind=ChannelConnection.Kind.INSTAGRAM, external_id=external_id
    ).first()
    if channel is None:
        channel = ChannelConnection(
            workspace=workspace,
            kind=ChannelConnection.Kind.INSTAGRAM,
            external_id=external_id,
        )
    channel.name = username or external_id
    channel.username = username
    channel.set_token(token)
    channel.webhook_secret = channel.webhook_secret or secrets.token_hex(24)

    validation_error = ""
    try:
        data = validate_instagram_token(external_id, token)
        channel.username = data.get("username", channel.username)
    except Exception as exc:  # noqa: BLE001
        validation_error = sanitize_channel_error(exc, token)

    if validation_error:
        channel.status = ChannelConnection.Status.ERROR
        channel.last_error = validation_error[:500]
        messages.error(request, f"Instagram tekshiruvi muvaffaqiyatsiz: {validation_error}")
    else:
        channel.status = ChannelConnection.Status.CONNECTED
        channel.last_error = ""
        messages.success(request, "Instagram akkaunti ulandi.")
    channel.save()

    audit_log(
        workspace=workspace,
        actor=request.user,
        action="channel.connect_instagram",
        obj=channel,
        message=channel.status,
        request=request,
    )
    return redirect("channels:integrations")


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
def instagram_oauth_start(request):
    workspace = request.workspace
    if not settings.META_APP_ID or not settings.META_APP_SECRET:
        messages.error(request, "Meta OAuth hali sozlanmagan (META_APP_ID/SECRET).")
        return redirect("channels:integrations")

    state = secrets.token_urlsafe(32)
    request.session["instagram_oauth_state"] = state
    request.session["instagram_oauth_workspace"] = str(workspace.pk)
    try:
        return redirect(instagram_oauth_url(state))
    except RuntimeError as exc:
        messages.error(request, f"OAuth havolasini yaratib bo'lmadi: {exc}")
        return redirect("channels:integrations")


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
def instagram_oauth_callback(request):
    workspace = request.workspace
    expected_state = request.session.pop("instagram_oauth_state", "")
    state_workspace = request.session.pop("instagram_oauth_workspace", "")
    state = request.GET.get("state", "")
    error = request.GET.get("error_description") or request.GET.get("error")
    code = request.GET.get("code", "")

    if error:
        messages.error(request, f"Meta avtorizatsiyasi bekor qildi: {error}")
        return redirect("channels:integrations")
    if (
        not state
        or not expected_state
        or not hmac.compare_digest(state, expected_state)
        or state_workspace != str(workspace.pk)
    ):
        messages.error(request, "OAuth state tekshiruvdan o'tmadi.")
        return redirect("channels:integrations")
    if not code:
        messages.error(request, "Avtorizatsiya kodi qaytmadi.")
        return redirect("channels:integrations")

    try:
        short_token = exchange_instagram_code(code)
        user_token, expires_at = get_long_lived_token(short_token)
        meta_user_id = get_meta_user_id(user_token)
        accounts = fetch_instagram_accounts(user_token)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Instagram OAuth xatosi")
        error = sanitize_channel_error(exc, settings.META_APP_SECRET, code)
        messages.error(request, f"Meta bilan ulanishda xatolik: {error}")
        return redirect("channels:integrations")

    if not accounts:
        messages.error(
            request,
            "Instagram biznes akkaunti topilmadi. Akkaunt professional rejimda "
            "va Facebook sahifasiga bog'langan bo'lishi kerak.",
        )
        return redirect("channels:integrations")

    created = 0
    for account in accounts:
        channel = workspace.channels.filter(
            kind=ChannelConnection.Kind.INSTAGRAM,
            external_id=account["instagram_id"],
        ).first()
        if channel is None:
            allowed, reason = enforce_channel_limit(workspace)
            if not allowed:
                messages.warning(request, reason)
                break
            channel = ChannelConnection(
                workspace=workspace,
                kind=ChannelConnection.Kind.INSTAGRAM,
                external_id=account["instagram_id"],
            )
        channel.name = (
            account["username"] or account["page_name"] or account["instagram_id"]
        )
        channel.meta_page_id = account["page_id"]
        channel.meta_user_id = meta_user_id
        channel.username = account["username"]
        channel.set_token(account["page_token"])
        channel.set_refresh_token(user_token)
        channel.token_expires_at = expires_at
        channel.webhook_secret = channel.webhook_secret or secrets.token_hex(24)
        channel.status = ChannelConnection.Status.CONNECTED
        channel.last_error = ""
        channel.save()
        created += 1

    if created:
        audit_log(
            workspace=workspace,
            actor=request.user,
            action="channel.connect_instagram_oauth",
            message=f"{created} ta akkaunt",
            request=request,
        )
        messages.success(request, f"{created} ta Instagram akkaunt ulandi.")
    return redirect("channels:integrations")


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def check_channel(request, channel_id):
    channel = get_object_or_404(ChannelConnection, pk=channel_id, workspace=request.workspace)
    try:
        if channel.kind == ChannelConnection.Kind.TELEGRAM:
            telegram_call(channel.get_token(), "getMe")
        elif channel.kind == ChannelConnection.Kind.INSTAGRAM:
            validate_instagram_token(channel.external_id, channel.get_token())
        channel.status = ChannelConnection.Status.CONNECTED
        channel.last_error = ""
        messages.success(request, "Ulanish ishlayapti.")
    except Exception as exc:  # noqa: BLE001
        error = sanitize_channel_error(exc, channel.get_token())
        channel.status = ChannelConnection.Status.ERROR
        channel.last_error = error[:500]
        messages.error(request, f"Ulanishda xatolik: {error}")
    channel.save(update_fields=["status", "last_error", "updated_at"])
    return redirect("channels:integrations")


@role_required(
    WorkspaceMembership.Role.OWNER,
    WorkspaceMembership.Role.ADMIN,
    WorkspaceMembership.Role.MANAGER,
)
@require_POST
def toggle_channel_ai(request, channel_id):
    channel = get_object_or_404(
        ChannelConnection, pk=channel_id, workspace=request.workspace
    )
    channel.is_ai_enabled = not channel.is_ai_enabled
    channel.save(update_fields=["is_ai_enabled", "updated_at"])
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="channel.toggle_ai",
        obj=channel,
        message="yoqilgan" if channel.is_ai_enabled else "o'chirilgan",
        request=request,
    )
    messages.success(
        request,
        f"{channel.name}: AI javoblari "
        f"{'yoqildi' if channel.is_ai_enabled else 'o‘chirildi'}.",
    )
    return redirect("channels:integrations")


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def disconnect_channel(request, channel_id):
    channel = get_object_or_404(ChannelConnection, pk=channel_id, workspace=request.workspace)
    if channel.kind == ChannelConnection.Kind.TELEGRAM and channel.access_token:
        delete_telegram_webhook(channel.get_token())
    if channel.kind == ChannelConnection.Kind.INSTAGRAM and channel.refresh_token:
        revoke_instagram_access(channel.get_refresh_token())
    channel.access_token = ""
    channel.refresh_token = ""
    channel.token_expires_at = None
    channel.webhook_secret = ""
    channel.status = ChannelConnection.Status.DISABLED
    channel.save(
        update_fields=[
            "access_token",
            "refresh_token",
            "token_expires_at",
            "webhook_secret",
            "status",
            "updated_at",
        ]
    )
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="channel.disconnect",
        obj=channel,
        request=request,
    )
    messages.success(request, "Kanal uzildi va token bekor qilindi.")
    return redirect("channels:integrations")


TELEGRAM_MEDIA_KEYS = (
    "photo",
    "video",
    "animation",
    "document",
    "voice",
    "audio",
    "video_note",
    "sticker",
)


def _telegram_media(message):
    for key in TELEGRAM_MEDIA_KEYS:
        value = message.get(key)
        if not value:
            continue
        if isinstance(value, list):
            value = max(value, key=lambda item: item.get("file_size") or 0)
        if not isinstance(value, dict):
            continue
        file_id = value.get("file_id") or (value.get("thumb") or {}).get("file_id")
        if file_id:
            return key, file_id
    return "", ""


@csrf_exempt
@require_POST
def telegram_webhook(request, channel_id):
    channel = get_object_or_404(
        ChannelConnection, pk=channel_id, kind=ChannelConnection.Kind.TELEGRAM
    )
    provided = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not channel.webhook_secret or not hmac.compare_digest(
        provided, channel.webhook_secret
    ):
        return JsonResponse({"ok": False, "error": "invalid secret"}, status=403)

    try:
        update = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "invalid json"}, status=400)
    if not isinstance(update, dict):
        return JsonResponse({"ok": False, "error": "invalid payload"}, status=400)

    update_id = update.get("update_id")
    if update_id is None:
        return JsonResponse({"ok": True})

    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict) or not isinstance(message.get("chat"), dict):
        return JsonResponse({"ok": True})

    edited = "edited_message" in update and "message" not in update

    chat = message["chat"]
    sender = message.get("from") or {}
    sender_info = {
        "id": sender.get("id") or chat.get("id"),
        "name": " ".join(
            filter(None, [sender.get("first_name"), sender.get("last_name")])
        )
        or chat.get("title", ""),
        "username": sender.get("username", ""),
    }
    media_type, media_file_id = _telegram_media(message)
    result = ingest_incoming_message(
        channel=channel,
        event_id=f"{channel.pk}:{update_id}",
        external_thread_id=chat["id"],
        external_message_id=message.get("message_id"),
        sender=sender_info,
        text=message.get("text") or message.get("caption", ""),
        media_type=media_type,
        media_file_id=media_file_id,
        raw=update,
        edited=edited,
    )
    if not result["duplicate"]:
        from apps.inbox.tasks import process_incoming_message

        process_incoming_message.delay(
            str(result["conversation"].pk),
            str(result["message"].pk),
            result["is_new"],
        )
    return JsonResponse({"ok": True})


@csrf_exempt
def instagram_webhook(request):
    if request.method == "GET":
        mode = request.GET.get("hub.mode")
        token = request.GET.get("hub.verify_token")
        challenge = request.GET.get("hub.challenge", "")
        if mode == "subscribe" and settings.META_WEBHOOK_VERIFY_TOKEN and hmac.compare_digest(
            token or "", settings.META_WEBHOOK_VERIFY_TOKEN
        ):
            return HttpResponse(challenge)
        return HttpResponse(status=403)

    if not settings.META_APP_SECRET:
        return JsonResponse({"ok": False, "error": "webhook secret sozlanmagan"}, status=403)

    signature = request.headers.get("X-Hub-Signature-256", "")
    expected = "sha256=" + hmac.new(
        settings.META_APP_SECRET.encode("utf-8"), request.body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return JsonResponse({"ok": False, "error": "invalid signature"}, status=403)

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"ok": False}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"ok": False}, status=400)

    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        channel = ChannelConnection.objects.filter(
            kind=ChannelConnection.Kind.INSTAGRAM,
            external_id=str(entry.get("id", "")),
            status=ChannelConnection.Status.CONNECTED,
        ).first()
        if channel is None:
            continue
        for event in entry.get("messaging") or []:
            if not isinstance(event, dict):
                continue
            message = event.get("message") or {}
            if not isinstance(message, dict):
                continue
            mid = message.get("mid")
            sender = event.get("sender", {}).get("id")
            if (
                not mid
                or not sender
                or message.get("is_echo")
                or str(sender) == str(channel.external_id)
            ):
                continue
            attachments = message.get("attachments") or []
            media_type = ""
            media_url = ""
            if attachments:
                attachment = attachments[0] or {}
                media_type = attachment.get("type", "")
                media_url = (attachment.get("payload") or {}).get("url", "")
            result = ingest_incoming_message(
                channel=channel,
                event_id=f"{channel.pk}:{mid}",
                external_thread_id=sender,
                external_message_id=mid,
                sender={"id": sender, "name": ""},
                text=message.get("text", ""),
                media_type=media_type,
                media_url=media_url,
                raw=event,
            )
            if not result["duplicate"]:
                from apps.inbox.tasks import process_incoming_message

                process_incoming_message.delay(
                    str(result["conversation"].pk),
                    str(result["message"].pk),
                    result["is_new"],
                )
    return JsonResponse({"ok": True})


def _parse_meta_signed_request(signed_request):
    if not settings.META_APP_SECRET or not signed_request or "." not in signed_request:
        return None
    encoded_sig, payload = signed_request.split(".", 1)
    try:
        signature = base64.urlsafe_b64decode(
            encoded_sig + "=" * (-len(encoded_sig) % 4)
        )
        expected = hmac.new(
            settings.META_APP_SECRET.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).digest()
    except (ValueError, TypeError):
        return None
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        data = json.loads(
            base64.urlsafe_b64decode(
                payload + "=" * (-len(payload) % 4)
            ).decode("utf-8")
        )
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _meta_signed_payload(request):
    signed = request.POST.get("signed_request", "")
    if not signed:
        try:
            body = json.loads(request.body.decode("utf-8") or "{}")
            signed = body.get("signed_request", "") if isinstance(body, dict) else ""
        except (ValueError, UnicodeDecodeError):
            signed = ""
    return _parse_meta_signed_request(signed)


@csrf_exempt
@require_POST
def meta_data_deletion(request):
    data = _meta_signed_payload(request)
    meta_user_id = str((data or {}).get("user_id", "") or "")
    if not meta_user_id:
        return JsonResponse({"error": "invalid signed_request"}, status=400)

    from apps.contacts.models import Contact
    from apps.inbox.models import Conversation

    code = secrets.token_urlsafe(24)
    deletion = MetaDeletionRequest.objects.create(code=code, meta_user_id=meta_user_id)
    contact_ids = list(
        Contact.objects.filter(instagram_id=meta_user_id).values_list("id", flat=True)
    )
    with transaction.atomic():
        if contact_ids:
            Conversation.objects.filter(contact_id__in=contact_ids).delete()
            Contact.objects.filter(id__in=contact_ids).delete()
        ChannelConnection.objects.filter(meta_user_id=meta_user_id).update(
            access_token="",
            refresh_token="",
            token_expires_at=None,
            webhook_secret="",
            status=ChannelConnection.Status.DISABLED,
        )
        deletion.status = MetaDeletionRequest.Status.COMPLETED
        deletion.completed_at = timezone.now()
        deletion.save(update_fields=["status", "completed_at"])

    status_url = (
        f"{settings.APP_BASE_URL.rstrip('/')}"
        f"/webhooks/meta/data-deletion/status/{code}/"
    )
    return JsonResponse({"url": status_url, "confirmation_code": code})


@require_GET
def meta_data_deletion_status(request, code):
    deletion = MetaDeletionRequest.objects.filter(code=code).first()
    if deletion is None:
        return JsonResponse({"error": "not found"}, status=404)
    return JsonResponse(
        {
            "confirmation_code": deletion.code,
            "status": deletion.status,
            "requested_at": deletion.created_at.isoformat(),
            "completed_at": (
                deletion.completed_at.isoformat() if deletion.completed_at else None
            ),
        }
    )


@csrf_exempt
@require_POST
def meta_deauthorize(request):
    data = _meta_signed_payload(request)
    meta_user_id = str((data or {}).get("user_id", "") or "")
    if not meta_user_id:
        return JsonResponse({"error": "invalid signed_request"}, status=400)
    ChannelConnection.objects.filter(meta_user_id=meta_user_id).update(
        access_token="",
        refresh_token="",
        token_expires_at=None,
        webhook_secret="",
        status=ChannelConnection.Status.DISABLED,
    )
    return JsonResponse({"ok": True})
