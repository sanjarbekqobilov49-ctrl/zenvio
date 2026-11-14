from django.urls import path

from . import views

app_name = "channels"

urlpatterns = [
    path("", views.integrations, name="integrations"),
    path("telegram/connect/", views.connect_telegram, name="connect_telegram"),
    path("instagram/connect/", views.connect_instagram, name="connect_instagram"),
    path("instagram/oauth/start/", views.instagram_oauth_start, name="instagram_oauth_start"),
    path(
        "instagram/oauth/callback/",
        views.instagram_oauth_callback,
        name="instagram_oauth_callback",
    ),
    path("<uuid:channel_id>/check/", views.check_channel, name="check"),
    path("<uuid:channel_id>/toggle-ai/", views.toggle_channel_ai, name="toggle_ai"),
    path("<uuid:channel_id>/disconnect/", views.disconnect_channel, name="disconnect"),
]
