from django import forms

from .models import Product


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = (
            "name",
            "sku",
            "category",
            "description",
            "price",
            "currency",
            "is_available",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
        labels = {
            "name": "Nomi",
            "sku": "Mahsulot kodi",
            "category": "Kategoriya",
            "description": "Tavsif",
            "price": "Narx (bo'sh qoldirsangiz AI taxmin qilmaydi)",
            "currency": "Valyuta",
            "is_available": "Mavjud",
        }

    def clean_price(self):
        price = self.cleaned_data.get("price")
        if price is not None and price < 0:
            raise forms.ValidationError("Narx manfiy bo'lishi mumkin emas.")
        return price
