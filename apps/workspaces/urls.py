from django.urls import path

from . import views

app_name = "workspaces"

urlpatterns = [
    path("onboarding/", views.onboarding, name="onboarding"),
    path("settings/", views.settings_view, name="settings"),
    path("team/", views.team, name="team"),
    path("team/invite/", views.invite_member, name="invite"),
    path("team/<uuid:membership_id>/role/", views.change_role, name="change_role"),
    path("team/<uuid:membership_id>/remove/", views.remove_member, name="remove_member"),
]
