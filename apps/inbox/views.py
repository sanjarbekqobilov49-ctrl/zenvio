import mimetypes

import requests
from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, TextField
from django.db.models.functions import Cast
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.channels.models import ChannelConnection
from apps.channels.services import telegram_call
from apps.core.permissions import OPERATION_ROLES, can_operate, role_required
from apps.core.services import audit_log, parse_uuid

from .forms import NoteForm, ReplyForm
from .models import Conversation, InternalNote, Message
from .services import send_operator_message


@role_required()
def conversation_list(request):
    workspace = request.workspace
    queryset = Conversation.objects.filter(workspace=workspace).select_related(
        "contact", "channel", "assigned_to"
    )

    status = request.GET.get("status", "")
    channel = request.GET.get("channel", "")
    operator = request.GET.get("operator", "")
    search = request.GET.get("q", "").strip()
    tag = request.GET.get("tag", "").strip()

    if status:
        queryset = queryset.filter(status=status)
    if channel:
        channel_uuid = parse_uuid(channel)
        queryset = (
            queryset.filter(channel_id=channel_uuid)
            if channel_uuid
            else queryset.none()
        )
    if operator == "me":
        queryset = queryset.filter(assigned_to=request.user)
    elif operator == "unassigned":
        queryset = queryset.filter(assigned_to__isnull=True)
    elif operator:
        queryset = (
            queryset.filter(assigned_to_id=int(operator))
            if operator.isdigit()
            else queryset.none()
        )
    if tag:
        queryset = queryset.annotate(
            tags_text=Cast("tags", output_field=TextField())
        ).filter(tags_text__icontains=tag)
    if search:
        queryset = queryset.filter(
            Q(contact__name__icontains=search)
            | Q(contact__username__icontains=search)
            | Q(subject__icontains=search)
            | Q(messages__body__icontains=search)
        ).distinct()

    counts = {
        "all": Conversation.objects.filter(workspace=workspace).count(),
        "open": Conversation.objects.filter(
            workspace=workspace, status=Conversation.Status.OPEN
        ).count(),
        "pending": Conversation.objects.filter(
            workspace=workspace, status=Conversation.Status.PENDING
        ).count(),
        "closed": Conversation.objects.filter(
            workspace=workspace, status=Conversation.Status.CLOSED
        ).count(),
    }

    paginator = Paginator(queryset, 25)
    page = paginator.get_page(request.GET.get("page"))
    context = {
        "page_obj": page,
        "conversations": page.object_list,
        "counts": counts,
        "channels": workspace.channels.all(),
        "members": workspace.memberships.select_related("user").filter(is_active=True),
        "filters": {
            "status": status,
            "channel": channel,
            "operator": operator,
            "q": search,
            "tag": tag,
        },
    }
    return render(request, "app/inbox_list.html", context)


@role_required()
def conversation_detail(request, conversation_id):
    conversation = get_object_or_404(
        Conversation.objects.select_related("contact", "channel", "assigned_to"),
        pk=conversation_id,
        workspace=request.workspace,
    )
    conversation.messages.filter(direction=Message.Direction.INBOUND, is_read=False).update(
        is_read=True
    )
    if conversation.unread_count:
        conversation.unread_count = 0
        conversation.save(update_fields=["unread_count"])

    orders = []
    if conversation.contact is not None:
        orders = conversation.contact.orders.all()[:5]

    return render(
        request,
        "app/inbox_detail.html",
        {
            "conversation": conversation,
            "messages": conversation.messages.select_related("author_user"),
            "notes": conversation.internal_notes.select_related("author"),
            "reply_form": ReplyForm(),
            "note_form": NoteForm(),
            "orders": orders,
            "can_operate": can_operate(request.membership),
        },
    )


INLINE_MEDIA_PREFIXES = ("image/", "video/", "audio/")
UNSAFE_INLINE_TYPES = {"image/svg+xml"}


@role_required()
def message_media(request, message_id):
    message = get_object_or_404(
        Message.objects.select_related("conversation__channel"),
        pk=message_id,
        conversation__workspace=request.workspace,
    )
    if message.media_url:
        return redirect(message.media_url)

    channel = message.conversation.channel
    if (
        not message.media_file_id
        or channel.kind != ChannelConnection.Kind.TELEGRAM
    ):
        raise Http404
    token = channel.get_token()
    if not token:
        raise Http404
    try:
        file_info = telegram_call(token, "getFile", {"file_id": message.media_file_id})
        file_path = file_info.get("file_path", "")
        if not file_path:
            raise Http404
        upstream = requests.get(
            f"{settings.TELEGRAM_API_BASE.rstrip('/')}/file/bot{token}/{file_path}",
            stream=True,
            timeout=20,
        )
        if not upstream.ok:
            raise Http404
    except Http404:
        raise
    except Exception:  # noqa: BLE001
        raise Http404 from None
    filename = file_path.rsplit("/", 1)[-1]
    filename = "".join(
        ch for ch in filename if ch.isalnum() or ch in "._-"
    ) or "file"
    content_type = (
        (upstream.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        or mimetypes.guess_type(filename)[0]
        or "application/octet-stream"
    )
    # Mijoz yuborgan faylni ilova domenida "inline" ko'rsatish xavfli: HTML yoki
    # SVG hujjat operator sessiyasida skript ishga tushirishi mumkin (XSS).
    # Shuning uchun faqat xavfsiz media turlari inline, qolganlari yuklab olinadi.
    is_safe_media = content_type.startswith(INLINE_MEDIA_PREFIXES) and (
        content_type not in UNSAFE_INLINE_TYPES
    )
    if not is_safe_media:
        content_type = "application/octet-stream"
    response = FileResponse(upstream.raw, content_type=content_type)
    disposition = "inline" if is_safe_media else "attachment"
    response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return response


@role_required(*OPERATION_ROLES)
@require_POST
def send_reply(request, conversation_id):
    conversation = get_object_or_404(
        Conversation, pk=conversation_id, workspace=request.workspace
    )
    if not can_operate(request.membership):
        messages.error(request, "Sizda javob yuborish ruxsati yo'q.")
        return redirect("inbox:detail", conversation_id=conversation.pk)

    form = ReplyForm(request.POST)
    if form.is_valid():
        message = send_operator_message(
            conversation, request.user, form.cleaned_data["body"]
        )
        if message.status == Message.Status.FAILED:
            messages.error(request, f"Xabar yuborilmadi: {message.error}")
        else:
            messages.success(request, "Javob yuborildi.")
    else:
        messages.error(request, "Xabar matnini kiriting.")
    return redirect("inbox:detail", conversation_id=conversation.pk)


@role_required(*OPERATION_ROLES)
@require_POST
def take_conversation(request, conversation_id):
    conversation = get_object_or_404(
        Conversation, pk=conversation_id, workspace=request.workspace
    )
    if not can_operate(request.membership):
        messages.error(request, "Ruxsat yo'q.")
        return redirect("inbox:detail", conversation_id=conversation.pk)
    conversation.take_by_operator(request.user)
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="inbox.take_conversation",
        obj=conversation,
        request=request,
    )
    messages.success(request, "Suhbat qabul qilindi. AI javobi to'xtatildi.")
    return redirect("inbox:detail", conversation_id=conversation.pk)


@role_required(*OPERATION_ROLES)
@require_POST
def return_to_ai(request, conversation_id):
    conversation = get_object_or_404(
        Conversation, pk=conversation_id, workspace=request.workspace
    )
    if not can_operate(request.membership):
        messages.error(request, "Ruxsat yo'q.")
        return redirect("inbox:detail", conversation_id=conversation.pk)
    conversation.return_to_ai()
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="inbox.return_to_ai",
        obj=conversation,
        request=request,
    )
    messages.success(request, "Suhbat yana AI rejimiga qaytarildi.")
    return redirect("inbox:detail", conversation_id=conversation.pk)


@role_required(*OPERATION_ROLES)
@require_POST
def change_status(request, conversation_id):
    conversation = get_object_or_404(
        Conversation, pk=conversation_id, workspace=request.workspace
    )
    new_status = request.POST.get("status")
    if new_status not in Conversation.Status.values:
        messages.error(request, "Noto'g'ri holat.")
        return redirect("inbox:detail", conversation_id=conversation.pk)
    conversation.status = new_status
    conversation.save(update_fields=["status", "updated_at"])
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="inbox.change_status",
        obj=conversation,
        message=new_status,
        request=request,
    )
    messages.success(request, "Suhbat holati yangilandi.")
    return redirect("inbox:detail", conversation_id=conversation.pk)


@role_required(*OPERATION_ROLES)
@require_POST
def add_note(request, conversation_id):
    conversation = get_object_or_404(
        Conversation, pk=conversation_id, workspace=request.workspace
    )
    form = NoteForm(request.POST)
    if form.is_valid():
        note = form.save(commit=False)
        note.conversation = conversation
        note.author = request.user
        note.save()
        messages.success(request, "Ichki izoh qo'shildi.")
    return redirect("inbox:detail", conversation_id=conversation.pk)
