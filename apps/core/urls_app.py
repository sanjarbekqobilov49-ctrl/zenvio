from django.urls import path

from apps.core import views

app_name = "app"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("reports/", views.reports, name="reports"),
    path("switch/<uuid:workspace_id>/", views.switch_workspace, name="switch_workspace"),
]
