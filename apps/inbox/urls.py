from django.urls import path

from . import views

app_name = "inbox"

urlpatterns = [
    path("", views.conversation_list, name="list"),
    path("<uuid:conversation_id>/", views.conversation_detail, name="detail"),
    path("messages/<uuid:message_id>/media/", views.message_media, name="message_media"),
    path("<uuid:conversation_id>/reply/", views.send_reply, name="reply"),
    path("<uuid:conversation_id>/take/", views.take_conversation, name="take"),
    path("<uuid:conversation_id>/return-ai/", views.return_to_ai, name="return_ai"),
    path("<uuid:conversation_id>/status/", views.change_status, name="change_status"),
    path("<uuid:conversation_id>/notes/", views.add_note, name="add_note"),
]
