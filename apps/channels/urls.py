from django.urls import path

from . import views

app_name = "channels_webhooks"

urlpatterns = [
    path("telegram/<uuid:channel_id>/", views.telegram_webhook, name="telegram_webhook"),
    path("instagram/", views.instagram_webhook, name="instagram_webhook"),
    path("meta/deauthorize/", views.meta_deauthorize, name="meta_deauthorize"),
    path("meta/data-deletion/", views.meta_data_deletion, name="meta_data_deletion"),
    path(
        "meta/data-deletion/status/<str:code>/",
        views.meta_data_deletion_status,
        name="meta_data_deletion_status",
    ),
]
