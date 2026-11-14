from django import forms
from django.forms import inlineformset_factory

from .models import Order, OrderItem


class OrderForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = (
            "contact",
            "status",
            "delivery_address",
            "notes",
            "assigned_to",
        )
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}
        labels = {
            "contact": "Mijoz",
            "status": "Buyurtma holati",
            "delivery_address": "Yetkazib berish manzili",
            "notes": "Izoh",
            "assigned_to": "Mas'ul xodim",
        }

    def __init__(self, *args, workspace=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["contact"].required = True
        if workspace is not None:
            self.fields["contact"].queryset = workspace.contacts.all()
            from apps.accounts.models import User

            user_ids = workspace.memberships.filter(is_active=True).values_list(
                "user_id", flat=True
            )
            self.fields["assigned_to"].queryset = User.objects.filter(id__in=user_ids)
        else:
            self.fields["contact"].queryset = self.fields["contact"].queryset.none()
            self.fields["assigned_to"].queryset = self.fields["assigned_to"].queryset.none()

    def save(self, commit=True):
        order = super().save(commit=False)
        order.contact = self.cleaned_data["contact"]
        if commit:
            order.save()
        return order


class OrderItemForm(forms.ModelForm):
    class Meta:
        model = OrderItem
        fields = ("product", "name", "quantity", "unit_price")
        widgets = {"unit_price": forms.NumberInput(attrs={"step": "0.01"})}

    def __init__(self, *args, workspace=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].required = False
        self.fields["name"].required = False
        if workspace is not None:
            self.fields["product"].queryset = workspace.products.all()

    def clean_quantity(self):
        quantity = self.cleaned_data.get("quantity")
        if quantity is None or quantity < 1:
            raise forms.ValidationError("Miqdor 1 yoki undan katta bo'lishi kerak.")
        return quantity

    def clean_unit_price(self):
        price = self.cleaned_data.get("unit_price")
        if price is None:
            raise forms.ValidationError("Narxni kiriting.")
        if not price.is_finite() or price < 0:
            raise forms.ValidationError("Narx manfiy yoki noto'g'ri bo'lishi mumkin emas.")
        return price

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("DELETE"):
            return cleaned
        if not cleaned.get("name") and cleaned.get("product"):
            cleaned["name"] = cleaned["product"].name
        if not cleaned.get("name"):
            raise forms.ValidationError("Mahsulot nomi yoki katalogdan mahsulot tanlang.")
        return cleaned


OrderItemFormSet = inlineformset_factory(
    Order,
    OrderItem,
    form=OrderItemForm,
    extra=2,
    can_delete=True,
)
