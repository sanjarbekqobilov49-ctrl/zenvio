from django import forms

from .models import InternalNote


class ReplyForm(forms.Form):
    body = forms.CharField(
        label="Javob",
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "Mijozga javob yozing...", "class": "form-control"}
        ),
    )


class NoteForm(forms.ModelForm):
    class Meta:
        model = InternalNote
        fields = ("body",)
        widgets = {
            "body": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Ichki izoh (mijozga ko'rinmaydi)"}
            )
        }
