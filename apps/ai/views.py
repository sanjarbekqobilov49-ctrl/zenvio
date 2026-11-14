from django.contrib import messages
from django.shortcuts import redirect, render

from apps.core.permissions import role_required
from apps.core.services import audit_log
from apps.workspaces.models import WorkspaceMembership

from .forms import AISettingsForm
from .models import AISettings
from .services import gather_context


@role_required()
def ai_settings_view(request):
    ai_settings, _ = AISettings.objects.get_or_create(workspace=request.workspace)
    can_edit = request.membership.is_manager
    if request.method == "POST":
        if not can_edit:
            messages.error(request, "AI sozlamalarini faqat administrator o'zgartira oladi.")
            return redirect("ai:settings")
        form = AISettingsForm(request.POST, instance=ai_settings)
        if form.is_valid():
            form.save()
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="ai.settings_update",
                obj=ai_settings,
                request=request,
            )
            messages.success(request, "AI sozlamalari saqlandi.")
            return redirect("ai:settings")
    else:
        form = AISettingsForm(instance=ai_settings)
    return render(
        request,
        "app/ai_settings.html",
        {"form": form, "ai_settings": ai_settings, "can_edit": can_edit},
    )


@role_required()
def ai_playground(request):
    result = None
    query = ""
    if request.method == "POST":
        query = (request.POST.get("query") or "").strip()
        if query:
            docs, products = gather_context(request.workspace, query)
            result = {
                "docs": docs,
                "products": products,
            }
    return render(
        request,
        "app/ai_playground.html",
        {"result": result, "query": query},
    )
