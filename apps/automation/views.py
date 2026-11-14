from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.permissions import role_required
from apps.core.services import audit_log
from apps.workspaces.models import WorkspaceMembership

from .forms import AutomationRuleForm
from .models import AutomationExecution, AutomationRule


@role_required()
def rule_list(request):
    rules = AutomationRule.objects.filter(workspace=request.workspace)
    executions = (
        AutomationExecution.objects.filter(rule__workspace=request.workspace)
        .select_related("rule", "conversation")
        .order_by("-created_at")[:20]
    )
    return render(
        request,
        "app/automation_list.html",
        {
            "rules": rules,
            "executions": executions,
            "can_manage": request.membership.is_manager,
        },
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER)
def rule_create(request):
    if request.method == "POST":
        form = AutomationRuleForm(request.POST)
        if form.is_valid():
            rule = form.save(commit=False)
            rule.workspace = request.workspace
            rule.save()
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="automation.create",
                obj=rule,
                request=request,
            )
            messages.success(request, "Qoida yaratildi.")
            return redirect("automation:list")
    else:
        form = AutomationRuleForm()
    return render(request, "app/automation_form.html", {"form": form, "is_new": True})


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER)
def rule_edit(request, rule_id):
    rule = get_object_or_404(AutomationRule, pk=rule_id, workspace=request.workspace)
    if request.method == "POST":
        form = AutomationRuleForm(request.POST, instance=rule)
        if form.is_valid():
            form.save()
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="automation.update",
                obj=rule,
                request=request,
            )
            messages.success(request, "Qoida yangilandi.")
            return redirect("automation:list")
    else:
        form = AutomationRuleForm(instance=rule)
    return render(request, "app/automation_form.html", {"form": form, "rule": rule, "is_new": False})


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER)
@require_POST
def rule_toggle(request, rule_id):
    rule = get_object_or_404(AutomationRule, pk=rule_id, workspace=request.workspace)
    rule.is_active = not rule.is_active
    rule.save(update_fields=["is_active", "updated_at"])
    messages.success(request, "Qoida holati o'zgartirildi.")
    return redirect("automation:list")


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def rule_delete(request, rule_id):
    rule = get_object_or_404(AutomationRule, pk=rule_id, workspace=request.workspace)
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="automation.delete",
        obj=rule,
        request=request,
    )
    rule.delete()
    messages.success(request, "Qoida o'chirildi.")
    return redirect("automation:list")
