import uuid

from django.db import models


class KnowledgeDocument(models.Model):
    class Kind(models.TextChoices):
        QA = "qa", "Savol-javob"
        BUSINESS = "business", "Biznes haqida"
        POLICY = "policy", "Qoidalar"
        DELIVERY = "delivery", "Yetkazib berish"
        PAYMENT = "payment", "To'lov"
        FAQ = "faq", "Ko'p so'raladigan savollar"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="knowledge_documents"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.QA)
    title = models.CharField("sarlavha", max_length=200)
    question = models.CharField("savol", max_length=300, blank=True)
    answer = models.TextField("javob", blank=True)
    content = models.TextField("qo'shimcha ma'lumot", blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Bilim hujjati"
        verbose_name_plural = "Bilim hujjatlari"
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title

    @property
    def search_text(self):
        return " ".join(
            filter(None, [self.title, self.question, self.answer, self.content])
        ).lower()
