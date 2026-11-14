from django import forms

from .models import AISettings


class AISettingsForm(forms.ModelForm):
    languages_input = forms.CharField(
        label="Tillar",
        required=False,
        help_text="Vergul bilan ajrating: uz, ru, en",
    )

    class Meta:
        model = AISettings
        fields = (
            "assistant_name",
            "tone",
            "business_info",
            "handoff_instructions",
            "is_enabled",
        )
        widgets = {
            "business_info": forms.Textarea(attrs={"rows": 3}),
            "handoff_instructions": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "assistant_name": "AI yordamchi nomi",
            "tone": "Javob uslubi",
            "business_info": "Biznes haqida",
            "handoff_instructions": "Operatorga topshirish qoidalari",
            "is_enabled": "AI yoqilgan",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["languages_input"].initial = ", ".join(
                self.instance.languages or []
            )

    def save(self, commit=True):
        obj = super().save(commit=False)
        raw = self.cleaned_data.get("languages_input", "")
        obj.languages = [item.strip() for item in raw.split(",") if item.strip()]
        if commit:
            obj.save()
        return obj
