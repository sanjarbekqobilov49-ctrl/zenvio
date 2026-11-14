from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from apps.workspaces.views import accept_invitation

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.profile, name="profile"),
    path("password/change/", views.password_change, name="password_change"),
    path("sessions/", views.sessions_view, name="sessions"),
    path(
        "sessions/<str:session_key>/revoke/",
        views.revoke_session,
        name="revoke_session",
    ),
    path(
        "sessions/revoke-others/",
        views.revoke_other_sessions,
        name="revoke_other_sessions",
    ),
    path("data/export/", views.export_data, name="export_data"),
    path("data/delete/", views.delete_account, name="delete_account"),
    path("verify-email/<str:token>/", views.verify_email, name="verify_email"),
    path(
        "verify-email/resend/",
        views.resend_email_verification,
        name="resend_email_verification",
    ),
    path(
        "verify-phone/send/",
        views.send_phone_verification,
        name="send_phone_verification",
    ),
    path(
        "verify-phone/confirm/",
        views.confirm_phone_verification,
        name="confirm_phone_verification",
    ),
    path("invite/<uuid:token>/", accept_invitation, name="accept_invitation"),
    path(
        "password-reset/",
        views.ThrottledPasswordResetView.as_view(
            template_name="accounts/password_reset_form.html",
            email_template_name="accounts/password_reset_email.txt",
            subject_template_name="accounts/password_reset_subject.txt",
            success_url=reverse_lazy("accounts:password_reset_done"),
        ),
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/password_reset_done.html"
        ),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            success_url=reverse_lazy("accounts:password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),
]
