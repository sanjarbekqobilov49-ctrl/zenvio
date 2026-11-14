from django.urls import path

from . import views

app_name = "automation"

urlpatterns = [
    path("", views.rule_list, name="list"),
    path("new/", views.rule_create, name="create"),
    path("<uuid:rule_id>/edit/", views.rule_edit, name="edit"),
    path("<uuid:rule_id>/toggle/", views.rule_toggle, name="toggle"),
    path("<uuid:rule_id>/delete/", views.rule_delete, name="delete"),
]
