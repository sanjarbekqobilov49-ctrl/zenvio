import uuid

from django.db import models


class UsageRecord(models.Model):
    class Kind(models.TextChoices):
        AI_REPLY = "ai_reply", "AI javobi"
        AI_TOKENS = "ai_tokens", "AI tokenlari"
        AI_COST = "ai_cost", "AI xarajati"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="usage_records"
    )
    kind = models.CharField(max_length=30, choices=Kind.choices)
    quantity = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cost = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    provider = models.CharField(max_length=40, blank=True)
    model = models.CharField(max_length=80, blank=True)
    conversation = models.ForeignKey(
        "inbox.Conversation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="usage_records",
    )
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Foydalanish yozuvi"
        verbose_name_plural = "Foydalanish yozuvlari"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["workspace", "kind", "created_at"])]

    def __str__(self):
        return f"{self.get_kind_display()} — {self.quantity}"
