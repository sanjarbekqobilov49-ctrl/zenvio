import logging
import uuid

from django.conf import settings
from django.db import models

logger = logging.getLogger("zenvio")


class Contact(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="contacts"
    )
    name = models.CharField("ism", max_length=150, blank=True)
    username = models.CharField("foydalanuvchi nomi", max_length=150, blank=True)
    telegram_id = models.CharField(max_length=64, blank=True)
    instagram_id = models.CharField(max_length=64, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField("ichki izoh", blank=True)
    tags = models.JSONField(default=list, blank=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_contacts",
    )
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Kontakt"
        verbose_name_plural = "Kontaktlar"
        ordering = ["-last_seen_at"]
        indexes = [
            models.Index(fields=["workspace", "telegram_id"]),
            models.Index(fields=["workspace", "instagram_id"]),
        ]

    def __str__(self):
        return self.name or self.username or self.phone or str(self.pk)

    @property
    def display_name(self):
        return self.name or self.username or self.phone or "Noma'lum mijoz"

    @classmethod
    def find_or_create_for_channel(cls, workspace, channel, external_user):
        """Kanal foydalanuvchisi uchun kontaktni topadi yoki yaratadi."""
        lookup = {}
        if channel.kind == "telegram":
            lookup["telegram_id"] = str(external_user.get("id", ""))
        else:
            lookup["instagram_id"] = str(external_user.get("id", ""))

        contact = None
        if any(lookup.values()):
            contact = cls.objects.filter(workspace=workspace, **lookup).first()
        if contact is None:
            from apps.billing.services import enforce_contact_limit

            allowed, reason = enforce_contact_limit(workspace)
            if not allowed:
                logger.warning("Kontakt limiti tufayli yaratilmadi: %s", reason)
                return None
            contact = cls.objects.create(
                workspace=workspace,
                name=external_user.get("name", ""),
                username=external_user.get("username", ""),
                **lookup,
            )
        return contact
