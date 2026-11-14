from django.urls import path

from . import views

app_name = "billing_webhooks"

urlpatterns = [
    path("<slug:provider>/", views.payment_webhook, name="payment"),
]
