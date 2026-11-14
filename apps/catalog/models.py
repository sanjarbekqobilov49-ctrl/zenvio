import uuid

from django.db import models


class Product(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.CASCADE, related_name="products"
    )
    name = models.CharField("nomi", max_length=200)
    sku = models.CharField("mahsulot kodi", max_length=80, blank=True)
    category = models.CharField("kategoriya", max_length=120, blank=True)
    description = models.TextField("tavsif", blank=True)
    price = models.DecimalField(
        "narx", max_digits=14, decimal_places=2, null=True, blank=True
    )
    currency = models.CharField(max_length=8, default="UZS")
    is_available = models.BooleanField("mavjud", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Mahsulot"
        verbose_name_plural = "Mahsulotlar"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "sku"],
                condition=~models.Q(sku=""),
                name="unique_sku_per_workspace",
            )
        ]

    def __str__(self):
        return self.name

    @property
    def price_display(self):
        if self.price is None:
            return "Narx aniqlanmagan"
        return f"{self.price:,.0f} {self.currency}".replace(",", " ")
