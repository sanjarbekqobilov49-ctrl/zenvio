from django import forms

from .models import KnowledgeDocument


class KnowledgeForm(forms.ModelForm):
    class Meta:
        model = KnowledgeDocument
        fields = ("kind", "title", "question", "answer", "content", "is_active")
        widgets = {
            "answer": forms.Textarea(attrs={"rows": 4}),
            "content": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "kind": "Turi",
            "title": "Sarlavha",
            "question": "Savol",
            "answer": "Javob",
            "content": "Qo'shimcha ma'lumot",
            "is_active": "Faol",
        }

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("answer") and not cleaned.get("content"):
            raise forms.ValidationError("Javob yoki qo'shimcha ma'lumot kiritilishi kerak.")
        return cleaned
