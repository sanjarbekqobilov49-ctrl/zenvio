import uuid

from django.db import models
from django.utils import timezone


class Plan(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    slug = models.SlugField(unique=True, max_length=60)
    description = models.TextField(blank=True)
    price_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    price_yearly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=8, default="UZS")
    max_channels = models.PositiveIntegerField(default=1)
    max_staff = models.PositiveIntegerField(default=1)
    max_contacts = models.PositiveIntegerField(default=100)
    monthly_ai_replies = models.PositiveIntegerField(default=100)
    max_ai_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    max_knowledge_docs = models.PositiveIntegerField(default=20)
    trial_days = models.PositiveIntegerField(default=14)
    features = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Tarif"
        verbose_name_plural = "Tariflar"
        ordering = ["sort_order", "price_monthly"]

    def __str__(self):
        return self.name

    @property
    def price_monthly_display(self):
        if not self.price_monthly:
            return "Bepul"
        return f"{self.price_monthly:,.0f} {self.currency}".replace(",", " ")


class Subscription(models.Model):
    class Status(models.TextChoices):
        TRIAL = "trial", "Sinov muddati"
        ACTIVE = "active", "Faol"
        PENDING = "pending", "To'lov kutilmoqda"
        EXPIRED = "expired", "Muddati tugagan"
        SUSPENDED = "suspended", "To'xtatilgan"
        CANCELED = "canceled", "Bekor qilingan"

    class Period(models.TextChoices):
        MONTHLY = "monthly", "Oylik"
        YEARLY = "yearly", "Yillik"

    ACTIVE_STATUSES = (Status.TRIAL, Status.ACTIVE)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="subscriptions"
    )
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.TRIAL
    )
    period = models.CharField(
        max_length=10, choices=Period.choices, default=Period.MONTHLY
    )

    started_at = models.DateTimeField(default=timezone.now)
    trial_end = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Obuna"
        verbose_name_plural = "Obunalar"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.workspace} — {self.plan.name} ({self.get_status_display()})"

    @property
    def is_active(self):
        if self.status not in self.ACTIVE_STATUSES:
            return False
        now = timezone.now()
        return self.current_period_end is None or self.current_period_end >= now


class PlanChange(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="plan_changes"
    )
    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="plan_changes",
    )
    old_plan = models.ForeignKey(
        Plan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    new_plan = models.ForeignKey(
        Plan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    changed_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="plan_changes",
    )
    reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Tarif o'zgarishi"
        verbose_name_plural = "Tarif o'zgarishlari"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.workspace} — {self.old_plan} → {self.new_plan}"


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        SUCCEEDED = "succeeded", "Muvaffaqiyatli"
        FAILED = "failed", "Muvaffaqiyatsiz"
        CANCELED = "canceled", "Bekor qilingan"
        REFUNDED = "refunded", "Qaytarilgan"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="payments"
    )
    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    provider = models.CharField(max_length=40, default="manual")
    provider_txn_id = models.CharField(max_length=120, unique=True)
    provider_ref = models.CharField(max_length=120, blank=True, db_index=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=8, default="UZS")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    payload = models.JSONField(default=dict, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "To'lov"
        verbose_name_plural = "To'lovlar"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.provider_txn_id} — {self.amount} {self.currency}"
