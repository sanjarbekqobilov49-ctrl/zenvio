from django import forms

from apps.billing.models import Plan

FEATURE_HELP = "Har bir qatorga bitta imkoniyat yozing."


class PlanForm(forms.ModelForm):
    features_input = forms.CharField(
        label="Imkoniyatlar",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text=FEATURE_HELP,
    )

    class Meta:
        model = Plan
        fields = (
            "name",
            "slug",
            "description",
            "price_monthly",
            "price_yearly",
            "currency",
            "max_channels",
            "max_staff",
            "max_contacts",
            "monthly_ai_replies",
            "max_ai_cost",
            "max_knowledge_docs",
            "trial_days",
            "is_active",
            "sort_order",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["features_input"].initial = "\n".join(self.instance.features or [])

    def clean(self):
        cleaned = super().clean()
        monthly = cleaned.get("price_monthly")
        yearly = cleaned.get("price_yearly")
        if monthly is not None and monthly < 0:
            self.add_error("price_monthly", "Narx manfiy bo'lishi mumkin emas.")
        if yearly is not None and yearly < 0:
            self.add_error("price_yearly", "Narx manfiy bo'lishi mumkin emas.")
        if monthly is not None and yearly is not None and (monthly == 0) != (yearly == 0):
            self.add_error(
                "price_monthly",
                "Oylik va yillik narx ikkalasi ham 0 yoki ikkalasi ham 0 dan katta bo'lishi kerak.",
            )
        trial_days = cleaned.get("trial_days")
        if trial_days is not None and trial_days > 365:
            self.add_error("trial_days", "Sinov muddati 365 kundan oshmasin.")
        return cleaned

    def save(self, commit=True):
        plan = super().save(commit=False)
        plan.features = [
            line.strip()
            for line in self.cleaned_data.get("features_input", "").splitlines()
            if line.strip()
        ]
        if commit:
            plan.save()
        return plan
