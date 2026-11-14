from django.urls import path

from . import views

app_name = "platform_admin"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("users/", views.users, name="users"),
    path("users/<int:user_id>/toggle/", views.toggle_user, name="toggle_user"),
    path("workspaces/", views.workspaces, name="workspaces"),
    path("workspaces/<uuid:workspace_id>/toggle/", views.toggle_workspace, name="toggle_workspace"),
    path("plans/", views.plans, name="plans"),
    path("plans/new/", views.plan_create, name="plan_create"),
    path("plans/<uuid:plan_id>/edit/", views.plan_edit, name="plan_edit"),
    path("payments/", views.payments, name="payments"),
    path("payments/<uuid:payment_id>/action/", views.payment_action, name="payment_action"),
    path("subscriptions/", views.subscriptions, name="subscriptions"),
    path(
        "subscriptions/<uuid:subscription_id>/extend/",
        views.subscription_extend,
        name="subscription_extend",
    ),
    path(
        "subscriptions/<uuid:subscription_id>/change-plan/",
        views.subscription_change_plan,
        name="subscription_change_plan",
    ),
    path("integrations/", views.integrations, name="integrations"),
    path("orders/", views.orders, name="orders"),
    path("audit/", views.audit, name="audit"),
]
