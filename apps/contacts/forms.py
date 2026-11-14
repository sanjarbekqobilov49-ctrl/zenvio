from django import forms

from .models import Contact


class ContactForm(forms.ModelForm):
    tags_input = forms.CharField(
        label="Teglar",
        required=False,
        help_text="Vergul bilan ajrating: vip, ulgurji, yangi",
    )

    class Meta:
        model = Contact
        fields = (
            "name",
            "username",
            "telegram_id",
            "instagram_id",
            "phone",
            "email",
            "notes",
            "assigned_to",
        )
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}
        labels = {
            "name": "Ism",
            "username": "Foydalanuvchi nomi",
            "telegram_id": "Telegram ID",
            "instagram_id": "Instagram ID",
            "phone": "Telefon",
            "email": "Pochta",
            "notes": "Ichki izoh",
            "assigned_to": "Mas'ul xodim",
        }

    def __init__(self, *args, workspace=None, **kwargs):
        super().__init__(*args, **kwargs)
        if workspace is not None:
            from apps.accounts.models import User

            user_ids = workspace.memberships.filter(is_active=True).values_list(
                "user_id", flat=True
            )
            self.fields["assigned_to"].queryset = User.objects.filter(id__in=user_ids)
        if self.instance.pk:
            self.fields["tags_input"].initial = ", ".join(self.instance.tags or [])

    def save(self, commit=True):
        contact = super().save(commit=False)
        raw = self.cleaned_data.get("tags_input", "")
        contact.tags = [tag.strip() for tag in raw.split(",") if tag.strip()]
        if commit:
            contact.save()
        return contact
