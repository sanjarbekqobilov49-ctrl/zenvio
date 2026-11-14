from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("", views.order_list, name="list"),
    path("new/", views.order_create, name="create"),
    path("<uuid:order_id>/", views.order_detail, name="detail"),
    path("<uuid:order_id>/status/", views.order_change_status, name="change_status"),
    path("<uuid:order_id>/mark-paid/", views.order_mark_paid, name="mark_paid"),
    path("<uuid:order_id>/items/", views.order_add_item, name="add_item"),
    path(
        "<uuid:order_id>/items/<uuid:item_id>/edit/",
        views.order_edit_item,
        name="edit_item",
    ),
    path(
        "<uuid:order_id>/items/<uuid:item_id>/delete/",
        views.order_delete_item,
        name="delete_item",
    ),
]
