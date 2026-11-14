from django import forms

from .models import ContactRequest


class ContactRequestForm(forms.ModelForm):
    class Meta:
        model = ContactRequest
        fields = ["kind", "name", "email", "phone", "company", "message"]
        widgets = {
            "message": forms.Textarea(attrs={"rows": 4}),
        }

    def clean_name(self):
        value = (self.cleaned_data.get("name") or "").strip()
        if len(value) < 2:
            raise forms.ValidationError("Ismingizni kiriting.")
        return value
