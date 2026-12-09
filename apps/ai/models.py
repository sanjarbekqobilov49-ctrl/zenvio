import uuid

from django.conf import settings
from django.db import models


class AISettings(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="ai_settings"
    )
    assistant_name = models.CharField(max_length=80, default="Zenvio AI")
    languages = models.JSONField(default=list, blank=True)
    tone = models.CharField(
        max_length=80,
        default="Muloyim, qisqa va aniq",
        help_text="Javob uslubi",
    )
    business_info = models.TextField(blank=True)
    handoff_instructions = models.TextField(
        blank=True,
        help_text="Qaysi holatlarda operatorga topshirish kerak",
    )
    is_enabled = models.BooleanField("AI yoqilgan", default=True)
    provider = models.CharField(max_length=40, blank=True)
    model = models.CharField(max_length=80, blank=True)
    temperature = models.FloatField(default=0.3)
    max_tokens = models.PositiveIntegerField(default=500)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "AI sozlamalari"
        verbose_name_plural = "AI sozlamalari"

    def __str__(self):
        return f"{self.workspace} — {self.assistant_name}"

    def save(self, *args, **kwargs):
        if not self.languages:
            self.languages = ["uz", "ru"]
        # provider/model bo'sh qoldiriladi: bo'sh qiymat global AI_PROVIDER va
        # AI_MODEL sozlamalarini bildiradi. Ilgari ular yaratilish paytidagi
        # qiymat bilan "muzlatib" qo'yilardi va .env o'zgarganda eski ish
        # maydonlari mock provayderda qolib ketardi.
        super().save(*args, **kwargs)

    @property
    def effective_provider(self):
        return (self.provider or settings.AI_PROVIDER or "").strip().lower()

    @property
    def effective_model(self):
        return self.model or settings.AI_MODEL
