from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.permissions import role_required

from .models import Notification


@role_required()
def notification_list(request):
    queryset = Notification.objects.filter(workspace=request.workspace).filter(
        Q(user=request.user) | Q(user__isnull=True)
    )
    return render(request, "app/notifications.html", {"notifications": queryset[:100]})


@role_required()
@require_POST
def mark_all_read(request):
    Notification.objects.filter(workspace=request.workspace).filter(
        Q(user=request.user) | Q(user__isnull=True), is_read=False
    ).update(is_read=True)
    messages.success(request, "Barcha bildirishnomalar o'qilgan deb belgilandi.")
    return redirect("notifications:list")


@role_required()
@require_POST
def mark_read(request, notification_id):
    notification = get_object_or_404(
        Notification,
        pk=notification_id,
        workspace=request.workspace,
    )
    if notification.user_id in (None, request.user.pk):
        notification.is_read = True
        notification.save(update_fields=["is_read"])
    return redirect("notifications:list")
