import uuid

from django.db import models


class ContactRequest(models.Model):
    class Kind(models.TextChoices):
        DEMO = "demo", "Demo so'rovi"
        QUESTION = "question", "Savol"
        PARTNERSHIP = "partnership", "Hamkorlik"

    class Status(models.TextChoices):
        NEW = "new", "Yangi"
        CONTACTED = "contacted", "Bog'lanilgan"
        CLOSED = "closed", "Yopilgan"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.DEMO)
    name = models.CharField("ism", max_length=150)
    email = models.EmailField("elektron pochta")
    phone = models.CharField("telefon", max_length=32, blank=True)
    company = models.CharField("kompaniya", max_length=150, blank=True)
    message = models.TextField("xabar", blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Aloqa so'rovi"
        verbose_name_plural = "Aloqa so'rovlari"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} — {self.get_kind_display()}"
