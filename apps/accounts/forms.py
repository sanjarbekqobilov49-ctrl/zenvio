from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


class RegistrationForm(UserCreationForm):
    full_name = forms.CharField(label="To'liq ism", max_length=150)
    email = forms.EmailField(label="Elektron pochta")
    phone = forms.CharField(label="Telefon", max_length=32, required=False)
    workspace_name = forms.CharField(label="Biznes nomi", max_length=150)

    class Meta:
        model = User
        fields = ("full_name", "email", "phone", "workspace_name", "password1", "password2")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("Bu pochta bilan foydalanuvchi allaqachon mavjud.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.full_name = self.cleaned_data["full_name"]
        user.phone = self.cleaned_data.get("phone", "")
        if commit:
            user.save()
        return user


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Elektron pochta",
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}),
    )
    password = forms.CharField(
        label="Parol",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("full_name", "email", "phone")
        labels = {
            "full_name": "To'liq ism",
            "email": "Elektron pochta",
            "phone": "Telefon",
        }

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Bu pochta band.")
        return email
