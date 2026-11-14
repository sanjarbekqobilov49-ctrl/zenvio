import uuid

from django.db import models


class AutomationRule(models.Model):
    class Trigger(models.TextChoices):
        NEW_CONVERSATION = "new_conversation", "Yangi suhbat"
        OUT_OF_HOURS = "out_of_hours", "Ish vaqtidan tashqari"
        KEYWORD = "keyword", "Kalit so'z"
        HANDOFF = "handoff", "Operatorga topshirish"

    class Action(models.TextChoices):
        SEND_MESSAGE = "send_message", "Xabar yuborish"
        TAG = "tag", "Teg qo'shish"
        HANDOFF = "handoff", "Operatorga topshirish"
        NOTIFY = "notify", "Bildirishnoma yuborish"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="automation_rules"
    )
    name = models.CharField(max_length=150)
    trigger = models.CharField(max_length=30, choices=Trigger.choices)
    keyword = models.CharField(max_length=120, blank=True)
    action = models.CharField(max_length=30, choices=Action.choices)
    message = models.TextField(blank=True)
    tag = models.CharField(max_length=60, blank=True)
    is_active = models.BooleanField(default=True)
    priority = models.PositiveIntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Avtomatlashtirish qoidasi"
        verbose_name_plural = "Avtomatlashtirish qoidalari"
        ordering = ["priority", "name"]

    def __str__(self):
        return self.name


class AutomationExecution(models.Model):
    class Status(models.TextChoices):
        SUCCESS = "success", "Muvaffaqiyatli"
        SKIPPED = "skipped", "O'tkazib yuborilgan"
        FAILED = "failed", "Xatolik"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rule = models.ForeignKey(
        AutomationRule, on_delete=models.CASCADE, related_name="executions"
    )
    conversation = models.ForeignKey(
        "inbox.Conversation",
        on_delete=models.CASCADE,
        related_name="automation_executions",
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=20, choices=Status.choices)
    detail = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Qoida bajarilishi"
        verbose_name_plural = "Qoida bajarilishlari"
        ordering = ["-created_at"]
