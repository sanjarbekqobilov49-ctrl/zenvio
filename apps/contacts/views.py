import csv

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, TextField
from django.db.models.functions import Cast
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.billing.services import enforce_contact_limit
from apps.core.permissions import role_required
from apps.core.services import audit_log
from apps.workspaces.models import WorkspaceMembership

from .forms import ContactForm
from .models import Contact


def _csv_safe(value):
    text = str(value or "")
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


@role_required()
def contact_list(request):
    workspace = request.workspace
    queryset = Contact.objects.filter(workspace=workspace).select_related("assigned_to")
    search = request.GET.get("q", "").strip()
    tag = request.GET.get("tag", "").strip()
    assigned = request.GET.get("assigned", "")
    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(username__icontains=search)
            | Q(phone__icontains=search)
            | Q(email__icontains=search)
        )
    if tag:
        queryset = queryset.annotate(
            tags_text=Cast("tags", output_field=TextField())
        ).filter(tags_text__icontains=tag)
    if assigned == "me":
        queryset = queryset.filter(assigned_to=request.user)
    elif assigned == "unassigned":
        queryset = queryset.filter(assigned_to__isnull=True)

    paginator = Paginator(queryset, 25)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "app/contacts_list.html",
        {"page_obj": page, "contacts": page.object_list, "q": search, "tag": tag, "assigned": assigned},
    )


@role_required(
    WorkspaceMembership.Role.OWNER,
    WorkspaceMembership.Role.ADMIN,
    WorkspaceMembership.Role.MANAGER,
    WorkspaceMembership.Role.OPERATOR,
)
def contact_create(request):
    workspace = request.workspace
    allowed, reason = enforce_contact_limit(workspace)
    if not allowed:
        messages.error(request, reason)
        return redirect("contacts:list")
    if request.method == "POST":
        form = ContactForm(request.POST, workspace=workspace)
        if form.is_valid():
            contact = form.save(commit=False)
            contact.workspace = workspace
            contact.save()
            audit_log(
                workspace=workspace,
                actor=request.user,
                action="contact.create",
                obj=contact,
                request=request,
            )
            messages.success(request, "Kontakt yaratildi.")
            return redirect("contacts:detail", contact_id=contact.pk)
    else:
        form = ContactForm(workspace=workspace)
    return render(request, "app/contact_form.html", {"form": form, "is_new": True})


@role_required()
def contact_detail(request, contact_id):
    contact = get_object_or_404(Contact, pk=contact_id, workspace=request.workspace)
    return render(
        request,
        "app/contact_detail.html",
        {
            "contact": contact,
            "conversations": contact.conversations.all()[:10],
            "orders": contact.orders.all()[:10],
        },
    )


@role_required(
    WorkspaceMembership.Role.OWNER,
    WorkspaceMembership.Role.ADMIN,
    WorkspaceMembership.Role.MANAGER,
    WorkspaceMembership.Role.OPERATOR,
)
def contact_edit(request, contact_id):
    contact = get_object_or_404(Contact, pk=contact_id, workspace=request.workspace)
    if request.method == "POST":
        form = ContactForm(request.POST, instance=contact, workspace=request.workspace)
        if form.is_valid():
            form.save()
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="contact.update",
                obj=contact,
                request=request,
            )
            messages.success(request, "Kontakt yangilandi.")
            return redirect("contacts:detail", contact_id=contact.pk)
    else:
        form = ContactForm(instance=contact, workspace=request.workspace)
    return render(
        request, "app/contact_form.html", {"form": form, "contact": contact, "is_new": False}
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
def contact_export(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="zenvio-contacts.csv"'
    writer = csv.writer(response)
    writer.writerow(["Ism", "Username", "Telegram ID", "Instagram ID", "Telefon", "Pochta", "Teglar"])
    for contact in Contact.objects.filter(workspace=request.workspace):
        writer.writerow(
            [
                _csv_safe(contact.name),
                _csv_safe(contact.username),
                _csv_safe(contact.telegram_id),
                _csv_safe(contact.instagram_id),
                _csv_safe(contact.phone),
                _csv_safe(contact.email),
                _csv_safe(",".join(contact.tags or [])),
            ]
        )
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="contact.export",
        message="CSV eksport",
        request=request,
    )
    return response


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def contact_delete(request, contact_id):
    contact = get_object_or_404(Contact, pk=contact_id, workspace=request.workspace)
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="contact.delete",
        obj=contact,
        request=request,
    )
    contact.delete()
    messages.success(request, "Kontakt o'chirildi.")
    return redirect("contacts:list")
