from django.urls import path

from .api import (
    ConversationDetailView,
    ConversationListView,
    HealthView,
    MeView,
    SendMessageView,
)

app_name = "api"

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("me/", MeView.as_view(), name="me"),
    path("conversations/", ConversationListView.as_view(), name="conversations"),
    path(
        "conversations/<uuid:conversation_id>/",
        ConversationDetailView.as_view(),
        name="conversation_detail",
    ),
    path(
        "conversations/<uuid:conversation_id>/messages/",
        SendMessageView.as_view(),
        name="send_message",
    ),
]
