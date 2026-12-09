import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


def unique_workspace_slug(name):
    base = slugify(name, allow_unicode=True)[:60] or "workspace"
    slug = base
    index = 2
    from .models import Workspace

    while Workspace.objects.filter(slug=slug).exists():
        slug = f"{base}-{index}"
        index += 1
    return slug


class Workspace(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField("biznes nomi", max_length=150)
    slug = models.SlugField("qisqa nom", max_length=80, unique=True, blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_workspaces",
        verbose_name="egasi",
    )
    logo_url = models.URLField("logotip", blank=True)
    activity_type = models.CharField("faoliyat turi", max_length=120, blank=True)
    description = models.TextField("biznes haqida", blank=True)
    phone = models.CharField("telefon", max_length=32, blank=True)
    email = models.EmailField("aloqa pochta", blank=True)
    address = models.CharField("manzil", max_length=255, blank=True)
    working_hours = models.CharField("ish vaqti", max_length=150, blank=True)
    timezone = models.CharField("vaqt zonasi", max_length=64, default="Asia/Tashkent")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Ish maydoni"
        verbose_name_plural = "Ish maydonlari"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_workspace_slug(self.name)
        super().save(*args, **kwargs)

    @property
    def active_subscription(self):
        from apps.billing.models import Subscription

        return (
            self.subscriptions.filter(
                status__in=[Subscription.Status.TRIAL, Subscription.Status.ACTIVE]
            )
            .select_related("plan")
            .order_by("-created_at")
            .first()
        )

    def membership_for(self, user):
        return self.memberships.filter(user=user, is_active=True).first()


class WorkspaceMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Biznes egasi"
        ADMIN = "admin", "Administrator"
        MANAGER = "manager", "Menejer"
        OPERATOR = "operator", "Operator"
        VIEWER = "viewer", "Kuzatuvchi"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships"
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.OPERATOR)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "A'zolik"
        verbose_name_plural = "A'zoliklar"
        unique_together = [("workspace", "user")]
        ordering = ["role", "created_at"]

    def __str__(self):
        return f"{self.user} — {self.workspace} ({self.get_role_display()})"

    @property
    def is_manager(self):
        return self.role in (self.Role.OWNER, self.Role.ADMIN)

    @property
    def can_operate(self):
        return self.role in (
            self.Role.OWNER,
            self.Role.ADMIN,
            self.Role.MANAGER,
            self.Role.OPERATOR,
        )


class Invitation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="invitations"
    )
    email = models.EmailField()
    role = models.CharField(
        max_length=20, choices=WorkspaceMembership.Role.choices,
        default=WorkspaceMembership.Role.OPERATOR,
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="sent_invitations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Taklif"
        verbose_name_plural = "Takliflar"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.email} → {self.workspace}"

    @property
    def is_valid(self):
        return self.accepted_at is None and self.expires_at > timezone.now()

    def accept(self, user):
        membership, created = WorkspaceMembership.objects.get_or_create(
            workspace=self.workspace,
            user=user,
            defaults={"role": self.role, "is_active": True},
        )
        if not created and not membership.is_active:
            # Avval o'chirilgan a'zolik yangi taklif bilan qayta faollashadi.
            membership.is_active = True
            if membership.role != WorkspaceMembership.Role.OWNER:
                membership.role = self.role
            membership.save(update_fields=["is_active", "role"])
        self.accepted_at = timezone.now()
        self.save(update_fields=["accepted_at"])
        return membership
