from django.urls import path

from . import views

app_name = "billing"

urlpatterns = [
    path("", views.billing_overview, name="overview"),
    path("subscribe/", views.start_subscription, name="subscribe"),
]
