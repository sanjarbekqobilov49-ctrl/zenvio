from django import forms
from django.conf import settings

from .models import Plan


class PlanChoiceForm(forms.Form):
    plan = forms.ModelChoiceField(
        queryset=Plan.objects.filter(is_active=True).order_by("sort_order"),
        label="Tarif",
    )
    period = forms.ChoiceField(
        choices=[("monthly", "Oylik"), ("yearly", "Yillik")],
        label="To'lov davri",
        initial="monthly",
    )
    provider = forms.ChoiceField(
        choices=[
            ("manual", "Karta orqali o'tkazma"),
            ("click", "Click"),
            ("payme", "Payme"),
        ],
        label="To'lov provayderi",
        initial="manual",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["plan"].queryset = Plan.objects.filter(is_active=True).order_by(
            "sort_order"
        )
        # Faqat sozlangan provayderlar ko'rsatiladi (Click/Payme kalitlari bo'lmasa yashiriladi).
        choices = [("manual", "Karta orqali o'tkazma")]
        if all([settings.CLICK_SECRET_KEY, settings.CLICK_SERVICE_ID, settings.CLICK_MERCHANT_ID]):
            choices.append(("click", "Click"))
        if all([settings.PAYME_MERCHANT_KEY, settings.PAYME_MERCHANT_ID]):
            choices.append(("payme", "Payme"))
        self.fields["provider"].choices = choices
