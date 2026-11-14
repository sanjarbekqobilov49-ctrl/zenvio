import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse


class Conversation(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Ochiq"
        PENDING = "pending", "Kutilmoqda"
        CLOSED = "closed", "Yopilgan"

    class AiMode(models.TextChoices):
        AUTO = "auto", "AI faol"
        HUMAN = "human", "Operator rejimi"
        HYBRID = "hybrid", "Aralash rejim"

    class Priority(models.TextChoices):
        LOW = "low", "Past"
        NORMAL = "normal", "Oddiy"
        HIGH = "high", "Yuqori"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="conversations"
    )
    channel = models.ForeignKey(
        "channels.ChannelConnection",
        on_delete=models.CASCADE,
        related_name="conversations",
    )
    contact = models.ForeignKey(
        "contacts.Contact",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="conversations",
    )
    external_thread_id = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    ai_mode = models.CharField(max_length=20, choices=AiMode.choices, default=AiMode.AUTO)
    ai_replied = models.BooleanField(default=False)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_conversations",
    )
    priority = models.CharField(
        max_length=20, choices=Priority.choices, default=Priority.NORMAL
    )
    subject = models.CharField(max_length=200, blank=True)
    tags = models.JSONField(default=list, blank=True)
    unread_count = models.PositiveIntegerField(default=0)
    last_message_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Suhbat"
        verbose_name_plural = "Suhbatlar"
        ordering = ["-last_message_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["channel", "external_thread_id"],
                condition=~models.Q(external_thread_id=""),
                name="unique_thread_per_channel",
            )
        ]
        indexes = [
            models.Index(fields=["workspace", "status"]),
            models.Index(fields=["workspace", "last_message_at"]),
        ]

    def __str__(self):
        return f"{self.contact or 'Mijoz'} — {self.get_status_display()}"

    def get_absolute_url(self):
        return reverse("inbox:detail", args=[self.pk])

    def last_message(self):
        return self.messages.order_by("-created_at").first()

    def take_by_operator(self, user):
        self.ai_mode = self.AiMode.HUMAN
        self.assigned_to = user
        self.status = self.Status.OPEN
        self.save(update_fields=["ai_mode", "assigned_to", "status", "updated_at"])

    def return_to_ai(self):
        self.ai_mode = self.AiMode.AUTO
        self.save(update_fields=["ai_mode", "updated_at"])


class Message(models.Model):
    class Direction(models.TextChoices):
        INBOUND = "in", "Kiruvchi"
        OUTBOUND = "out", "Chiquvchi"

    class AuthorType(models.TextChoices):
        CONTACT = "contact", "Mijoz"
        AI = "ai", "AI"
        OPERATOR = "operator", "Operator"
        SYSTEM = "system", "Tizim"

    class Status(models.TextChoices):
        QUEUED = "queued", "Navbatda"
        SENT = "sent", "Yuborilgan"
        DELIVERED = "delivered", "Yetkazilgan"
        FAILED = "failed", "Xatolik"
        SIMULATED = "simulated", "Sinov rejimi"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    direction = models.CharField(max_length=10, choices=Direction.choices)
    author_type = models.CharField(max_length=20, choices=AuthorType.choices)
    author_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_messages",
    )
    body = models.TextField("matn", blank=True)
    media_type = models.CharField(max_length=40, blank=True)
    media_url = models.URLField(blank=True)
    media_file_id = models.CharField(max_length=255, blank=True)
    external_id = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    error = models.CharField(max_length=500, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Xabar"
        verbose_name_plural = "Xabarlar"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "external_id"],
                condition=~models.Q(external_id=""),
                name="unique_message_external_id",
            )
        ]
        indexes = [models.Index(fields=["conversation", "created_at"])]

    def __str__(self):
        return f"{self.get_author_type_display()}: {self.body[:40]}"


class InternalNote(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="internal_notes"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="internal_notes",
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Ichki izoh"
        verbose_name_plural = "Ichki izohlar"
        ordering = ["created_at"]

    def __str__(self):
        return self.body[:50]
