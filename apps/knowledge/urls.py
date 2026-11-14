from django.urls import path

from . import views

app_name = "knowledge"

urlpatterns = [
    path("", views.knowledge_list, name="list"),
    path("new/", views.knowledge_create, name="create"),
    path("<uuid:document_id>/edit/", views.knowledge_edit, name="edit"),
    path("<uuid:document_id>/delete/", views.knowledge_delete, name="delete"),
]
