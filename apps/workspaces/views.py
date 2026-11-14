from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.billing.services import enforce_staff_limit
from apps.core.permissions import role_required
from apps.core.services import audit_log, notify

from .forms import InviteForm, MemberRoleForm, WorkspaceForm
from .models import Invitation, Workspace, WorkspaceMembership


@login_required
def onboarding(request):
    if request.method == "POST":
        if (
            request.user.owned_workspaces.count()
            >= settings.MAX_WORKSPACES_PER_USER
        ):
            messages.error(
                request,
                f"Bitta foydalanuvchi uchun {settings.MAX_WORKSPACES_PER_USER} ta ish maydoni limiti bor.",
            )
            return redirect("app:dashboard")
        form = WorkspaceForm(request.POST)
        if form.is_valid():
            workspace = form.save(commit=False)
            workspace.owner = request.user
            workspace.save()
            request.session["workspace_id"] = str(workspace.pk)
            audit_log(
                workspace=workspace,
                actor=request.user,
                action="workspace.create",
                obj=workspace,
                request=request,
            )
            messages.success(request, "Yangi ish maydoni yaratildi.")
            return redirect("app:dashboard")
    else:
        form = WorkspaceForm()
    return render(request, "app/workspace_onboarding.html", {"form": form})


@role_required()
def settings_view(request):
    workspace = request.workspace
    can_edit = request.membership.is_manager
    if request.method == "POST":
        if not can_edit:
            messages.error(request, "Sozlamalarni faqat administrator o'zgartira oladi.")
            return redirect("workspaces:settings")
        form = WorkspaceForm(request.POST, instance=workspace)
        if form.is_valid():
            form.save()
            audit_log(
                workspace=workspace,
                actor=request.user,
                action="workspace.update",
                obj=workspace,
                request=request,
            )
            messages.success(request, "Ish maydoni sozlamalari saqlandi.")
            return redirect("workspaces:settings")
    else:
        form = WorkspaceForm(instance=workspace)
    return render(
        request, "app/workspace_settings.html", {"form": form, "can_edit": can_edit}
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
def team(request):
    workspace = request.workspace
    memberships = workspace.memberships.select_related("user").order_by("created_at")
    invitations = workspace.invitations.filter(accepted_at__isnull=True).order_by("-created_at")
    invite_form = InviteForm()
    return render(
        request,
        "app/team.html",
        {
            "memberships": memberships,
            "invitations": invitations,
            "invite_form": invite_form,
            "member_role_form": MemberRoleForm(),
        },
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def invite_member(request):
    workspace = request.workspace
    allowed, reason = enforce_staff_limit(workspace)
    if not allowed:
        messages.error(request, reason)
        return redirect("workspaces:team")

    form = InviteForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Pochta yoki rolni to'g'ri kiriting.")
        return redirect("workspaces:team")

    email = form.cleaned_data["email"]
    role = form.cleaned_data["role"]
    if (
        role == WorkspaceMembership.Role.ADMIN
        and request.membership.role != WorkspaceMembership.Role.OWNER
    ):
        messages.error(request, "Administratorni faqat biznes egasi taklif qiladi.")
        return redirect("workspaces:team")
    existing_user = workspace.memberships.filter(user__email=email).first()
    if existing_user:
        messages.info(request, "Bu foydalanuvchi allaqachon jamoada.")
        return redirect("workspaces:team")

    invitation = Invitation.objects.create(
        workspace=workspace,
        email=email,
        role=role,
        invited_by=request.user,
        expires_at=timezone.now() + timedelta(days=7),
    )
    link = settings.APP_BASE_URL.rstrip("/") + reverse(
        "accounts:accept_invitation", args=[invitation.token]
    )
    send_mail(
        subject=f"{workspace.name} — Zenvio taklifi",
        message=(
            f"Salom!\n\n{request.user.display_name} sizni {workspace.name} ish maydoniga "
            f"«{invitation.get_role_display()}» sifatida taklif qildi.\n\n"
            f"Qabul qilish uchun havola: {link}\n\nHavola 7 kun amal qiladi."
        ),
        from_email=None,
        recipient_list=[email],
        fail_silently=True,
    )
    audit_log(
        workspace=workspace,
        actor=request.user,
        action="workspace.invite",
        obj=invitation,
        message=email,
        request=request,
    )
    messages.success(request, "Taklif yuborildi.")
    return redirect("workspaces:team")


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def change_role(request, membership_id):
    workspace = request.workspace
    membership = get_object_or_404(WorkspaceMembership, pk=membership_id, workspace=workspace)
    if membership.role == WorkspaceMembership.Role.OWNER:
        messages.error(request, "Biznes egasining rolini o'zgartirib bo'lmaydi.")
        return redirect("workspaces:team")
    if (
        membership.role == WorkspaceMembership.Role.ADMIN
        and request.membership.role != WorkspaceMembership.Role.OWNER
    ):
        messages.error(request, "Administrator rolini faqat biznes egasi o'zgartiradi.")
        return redirect("workspaces:team")
    form = MemberRoleForm(request.POST)
    if form.is_valid():
        if (
            form.cleaned_data["role"] == WorkspaceMembership.Role.ADMIN
            and request.membership.role != WorkspaceMembership.Role.OWNER
        ):
            messages.error(request, "Administrator rolini faqat biznes egasi beradi.")
            return redirect("workspaces:team")
        membership.role = form.cleaned_data["role"]
        membership.save(update_fields=["role"])
        audit_log(
            workspace=workspace,
            actor=request.user,
            action="workspace.change_role",
            obj=membership,
            message=membership.role,
            request=request,
        )
        messages.success(request, "Rol yangilandi.")
    return redirect("workspaces:team")


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def remove_member(request, membership_id):
    workspace = request.workspace
    membership = get_object_or_404(WorkspaceMembership, pk=membership_id, workspace=workspace)
    if membership.role == WorkspaceMembership.Role.OWNER:
        messages.error(request, "Biznes egasini jamoadan chiqarib bo'lmaydi.")
        return redirect("workspaces:team")
    if (
        membership.role == WorkspaceMembership.Role.ADMIN
        and request.membership.role != WorkspaceMembership.Role.OWNER
    ):
        messages.error(request, "Administratorni faqat biznes egasi chiqaradi.")
        return redirect("workspaces:team")
    audit_log(
        workspace=workspace,
        actor=request.user,
        action="workspace.remove_member",
        obj=membership,
        message=str(membership.user),
        request=request,
    )
    membership.delete()
    messages.success(request, "Xodim jamoadan chiqarildi.")
    return redirect("workspaces:team")


@login_required
def accept_invitation(request, token):
    invitation = get_object_or_404(Invitation, token=token)
    if not invitation.is_valid:
        messages.error(request, "Taklif eskirgan yoki allaqachon qabul qilingan.")
        return redirect("public:home")
    if request.user.email.lower() != invitation.email.lower():
        messages.error(request, "Taklif boshqa pochta manziliga yuborilgan.")
        return redirect("public:home")
    if not request.user.email_verified:
        messages.error(
            request,
            "Taklifni qabul qilishdan oldin elektron pochtangizni tasdiqlang.",
        )
        return redirect("accounts:profile")

    existing_membership = invitation.workspace.memberships.filter(
        user=request.user, is_active=True
    ).first()
    if existing_membership is None:
        allowed, reason = enforce_staff_limit(invitation.workspace)
        if not allowed:
            messages.error(request, reason)
            return redirect("public:home")

    membership = invitation.accept(request.user)
    request.session["workspace_id"] = str(invitation.workspace_id)
    audit_log(
        workspace=invitation.workspace,
        actor=request.user,
        action="workspace.accept_invitation",
        obj=invitation,
        request=request,
    )
    notify(
        workspace=invitation.workspace,
        title="Yangi xodim qo'shildi",
        body=f"{request.user.display_name} jamoaga qo'shildi.",
        kind="success",
    )
    messages.success(
        request,
        f"{invitation.workspace.name} ish maydoniga «{membership.get_role_display()}» sifatida qo'shildingiz.",
    )
    return redirect("app:dashboard")
