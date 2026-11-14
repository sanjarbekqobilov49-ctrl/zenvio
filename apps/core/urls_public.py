from django.urls import path

from . import views

app_name = "public"

urlpatterns = [
    path("", views.home, name="home"),
    path("imkoniyatlar/", views.features, name="features"),
    path("tariflar/", views.pricing, name="pricing"),
    path("faq/", views.faq, name="faq"),
    path("aloqa/", views.contact, name="contact"),
    path("maxfiylik/", views.privacy, name="privacy"),
    path("shartlar/", views.terms, name="terms"),
]
