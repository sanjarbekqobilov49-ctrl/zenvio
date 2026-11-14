from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("", views.product_list, name="list"),
    path("new/", views.product_create, name="create"),
    path("<uuid:product_id>/edit/", views.product_edit, name="edit"),
    path("<uuid:product_id>/toggle/", views.product_toggle, name="toggle"),
    path("<uuid:product_id>/delete/", views.product_delete, name="delete"),
]
