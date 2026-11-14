from django import forms

from .models import Invitation, Workspace, WorkspaceMembership


class WorkspaceForm(forms.ModelForm):
    class Meta:
        model = Workspace
        fields = (
            "name",
            "logo_url",
            "activity_type",
            "description",
            "phone",
            "email",
            "address",
            "working_hours",
            "timezone",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
        labels = {
            "name": "Biznes nomi",
            "logo_url": "Logotip havolasi",
            "activity_type": "Faoliyat turi",
            "description": "Biznes haqida",
            "phone": "Telefon",
            "email": "Aloqa pochta",
            "address": "Manzil",
            "working_hours": "Ish vaqti",
            "timezone": "Vaqt zonasi",
        }


class InviteForm(forms.Form):
    email = forms.EmailField(label="Xodim pochta manzili")
    role = forms.ChoiceField(
        label="Rol",
        choices=[
            (WorkspaceMembership.Role.ADMIN, "Administrator"),
            (WorkspaceMembership.Role.MANAGER, "Menejer"),
            (WorkspaceMembership.Role.OPERATOR, "Operator"),
            (WorkspaceMembership.Role.VIEWER, "Kuzatuvchi"),
        ],
    )

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class MemberRoleForm(forms.Form):
    role = forms.ChoiceField(
        label="Rol",
        choices=[
            (WorkspaceMembership.Role.ADMIN, "Administrator"),
            (WorkspaceMembership.Role.MANAGER, "Menejer"),
            (WorkspaceMembership.Role.OPERATOR, "Operator"),
            (WorkspaceMembership.Role.VIEWER, "Kuzatuvchi"),
        ],
    )

