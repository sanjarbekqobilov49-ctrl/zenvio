import uuid

from django.db import models

from apps.core.crypto import decrypt, encrypt, mask


class ChannelConnection(models.Model):
    class Kind(models.TextChoices):
        TELEGRAM = "telegram", "Telegram"
        INSTAGRAM = "instagram", "Instagram"

    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        CONNECTED = "connected", "Ulangan"
        ERROR = "error", "Xatolik"
        DISABLED = "disabled", "O'chirilgan"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="channels"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    name = models.CharField(max_length=120)
    external_id = models.CharField("tashqi ID", max_length=120, blank=True)
    meta_page_id = models.CharField("Meta page ID", max_length=120, blank=True)
    meta_user_id = models.CharField("Meta user ID", max_length=120, blank=True, db_index=True)
    username = models.CharField(max_length=120, blank=True)
    access_token = models.TextField("token (shifrlangan)", blank=True)
    refresh_token = models.TextField("refresh token (shifrlangan)", blank=True)
    webhook_secret = models.CharField(max_length=128, blank=True)
    token_expires_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    is_ai_enabled = models.BooleanField("AI yoqilgan", default=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Kanal ulanishi"
        verbose_name_plural = "Kanal ulanishlari"
        ordering = ["kind", "name"]

    def __str__(self):
        return f"{self.get_kind_display()} — {self.name}"

    def set_token(self, raw_token):
        self.access_token = encrypt(raw_token)

    def get_token(self):
        return decrypt(self.access_token)

    def set_refresh_token(self, raw_token):
        self.refresh_token = encrypt(raw_token)

    def get_refresh_token(self):
        return decrypt(self.refresh_token)

    @property
    def token_hint(self):
        token = self.get_token()
        return mask(token) if token else ""

    @property
    def is_connected(self):
        return self.status == self.Status.CONNECTED

    @property
    def token_is_expired(self):
        from django.utils import timezone

        return self.token_expires_at is not None and self.token_expires_at <= timezone.now()

    @property
    def webhook_url(self):
        from django.urls import reverse

        path = reverse("channels_webhooks:telegram_webhook", args=[self.id])
        from django.conf import settings

        return f"{settings.APP_BASE_URL.rstrip('/')}{path}"


class MetaDeletionRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        COMPLETED = "completed", "Bajarilgan"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=64, unique=True)
    meta_user_id = models.CharField(max_length=120, db_index=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Meta ma'lumot o'chirish so'rovi"
        verbose_name_plural = "Meta ma'lumot o'chirish so'rovlari"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.meta_user_id} — {self.get_status_display()}"
