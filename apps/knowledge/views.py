from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.billing.services import plan_for
from apps.core.permissions import role_required
from apps.core.services import audit_log
from apps.workspaces.models import WorkspaceMembership

from .forms import KnowledgeForm
from .models import KnowledgeDocument


@role_required()
def knowledge_list(request):
    queryset = KnowledgeDocument.objects.filter(workspace=request.workspace)
    search = request.GET.get("q", "").strip()
    kind = request.GET.get("kind", "")
    if search:
        queryset = queryset.filter(
            Q(title__icontains=search)
            | Q(question__icontains=search)
            | Q(answer__icontains=search)
            | Q(content__icontains=search)
        )
    if kind:
        queryset = queryset.filter(kind=kind)
    paginator = Paginator(queryset, 25)
    page = paginator.get_page(request.GET.get("page"))
    plan = plan_for(request.workspace)
    used = KnowledgeDocument.objects.filter(workspace=request.workspace).count()
    return render(
        request,
        "app/knowledge_list.html",
        {
            "page_obj": page,
            "documents": page.object_list,
            "kinds": KnowledgeDocument.Kind.choices,
            "q": search,
            "kind": kind,
            "plan": plan,
            "used": used,
            "limit": plan.max_knowledge_docs if plan else None,
        },
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER)
def knowledge_create(request):
    plan = plan_for(request.workspace)
    used = KnowledgeDocument.objects.filter(workspace=request.workspace).count()
    if plan is not None and used >= plan.max_knowledge_docs:
        messages.error(request, f"{plan.name} tarifida {plan.max_knowledge_docs} ta hujjat ruxsat etilgan.")
        return redirect("knowledge:list")
    if request.method == "POST":
        form = KnowledgeForm(request.POST)
        if form.is_valid():
            doc = form.save(commit=False)
            doc.workspace = request.workspace
            doc.save()
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="knowledge.create",
                obj=doc,
                request=request,
            )
            messages.success(request, "Bilim hujjati qo'shildi.")
            return redirect("knowledge:list")
    else:
        form = KnowledgeForm()
    return render(request, "app/knowledge_form.html", {"form": form, "is_new": True})


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER)
def knowledge_edit(request, document_id):
    doc = get_object_or_404(KnowledgeDocument, pk=document_id, workspace=request.workspace)
    if request.method == "POST":
        form = KnowledgeForm(request.POST, instance=doc)
        if form.is_valid():
            form.save()
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="knowledge.update",
                obj=doc,
                request=request,
            )
            messages.success(request, "Bilim hujjati yangilandi.")
            return redirect("knowledge:list")
    else:
        form = KnowledgeForm(instance=doc)
    return render(
        request, "app/knowledge_form.html", {"form": form, "document": doc, "is_new": False}
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER)
@require_POST
def knowledge_delete(request, document_id):
    doc = get_object_or_404(KnowledgeDocument, pk=document_id, workspace=request.workspace)
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="knowledge.delete",
        obj=doc,
        request=request,
    )
    doc.delete()
    messages.success(request, "Hujjat o'chirildi.")
    return redirect("knowledge:list")
