from django.apps import AppConfig


class WorkspacesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.workspaces"
    verbose_name = "Ish maydonlari"

    def ready(self):
        from . import signals  # noqa: F401
