from django import forms

from .models import AutomationRule


class AutomationRuleForm(forms.ModelForm):
    class Meta:
        model = AutomationRule
        fields = (
            "name",
            "trigger",
            "keyword",
            "action",
            "message",
            "tag",
            "is_active",
            "priority",
        )
        widgets = {"message": forms.Textarea(attrs={"rows": 3})}
        labels = {
            "name": "Qoida nomi",
            "trigger": "Ishga tushish sharti",
            "keyword": "Kalit so'z",
            "action": "Amal",
            "message": "Xabar matni",
            "tag": "Teg",
            "is_active": "Faol",
            "priority": "Ustuvorlik (kichik raqam avval ishlaydi)",
        }

    def clean(self):
        cleaned = super().clean()
        trigger = cleaned.get("trigger")
        if trigger == AutomationRule.Trigger.KEYWORD and not cleaned.get("keyword"):
            raise forms.ValidationError("Kalit so'z triggeri uchun kalit so'z majburiy.")
        if cleaned.get("action") == AutomationRule.Action.SEND_MESSAGE and not cleaned.get("message"):
            raise forms.ValidationError("Xabar yuborish amali uchun matn majburiy.")
        if cleaned.get("action") == AutomationRule.Action.TAG and not cleaned.get("tag"):
            raise forms.ValidationError("Teg qo'shish amali uchun teg nomi majburiy.")
        return cleaned
