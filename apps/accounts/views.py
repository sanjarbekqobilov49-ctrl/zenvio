import json
import logging

from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import PasswordResetView
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.core.services import audit_log, client_ip

from .forms import EmailAuthenticationForm, ProfileForm, RegistrationForm
from .verification import (
    check_phone_code,
    read_email_token,
    send_email_verification,
    send_phone_code,
)

logger = logging.getLogger("zenvio")

MAX_LOGIN_ATTEMPTS = 5
LOGIN_LOCK_SECONDS = 900
MAX_REGISTER_ATTEMPTS = 10
MAX_PASSWORD_RESET_ATTEMPTS = 5
RATE_LIMIT_WINDOW_SECONDS = 3600


def _throttle_key(request, email):
    return f"login-attempts:{client_ip(request)}:{email.lower()}"


def _rate_limited(key, limit, window=RATE_LIMIT_WINDOW_SECONDS):
    attempts = cache.get(key, 0)
    if attempts >= limit:
        return True
    cache.set(key, attempts + 1, window)
    return False


def _safe_next(request, url):
    if not url:
        return ""
    if url_has_allowed_host_and_scheme(
        url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return url
    return ""


def register(request):
    if request.user.is_authenticated:
        return redirect("app:dashboard")
    if request.method == "POST":
        if _rate_limited(
            f"register-attempts:{client_ip(request)}", MAX_REGISTER_ATTEMPTS
        ):
            messages.error(
                request, "Juda ko'p ro'yxatdan o'tish urinishi. Keyinroq qayta urinib ko'ring."
            )
            return render(
                request,
                "accounts/register.html",
                {"form": RegistrationForm(request.POST)},
                status=429,
            )
        form = RegistrationForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                from apps.workspaces.models import Workspace

                workspace = Workspace.objects.create(
                    name=form.cleaned_data["workspace_name"],
                    owner=user,
                    email=user.email,
                    phone=user.phone,
                )
            audit_log(
                workspace=workspace,
                actor=user,
                action="account.register",
                obj=user,
                message="Foydalanuvchi va ish maydoni yaratildi.",
                request=request,
            )
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            request.session["workspace_id"] = str(workspace.pk)
            try:
                send_email_verification(user, request)
                messages.info(
                    request,
                    "Tasdiqlash havolasi elektron pochtangizga yuborildi.",
                )
            except Exception:  # noqa: BLE001
                logger.exception("Tasdiqlash xatini yuborishda xatolik")
                messages.warning(
                    request,
                    "Tasdiqlash xatini yuborib bo'lmadi. Profildan qayta so'rashingiz mumkin.",
                )
            messages.success(request, "Xush kelibsiz! Ish maydoningiz tayyor.")
            return redirect("app:dashboard")
    else:
        form = RegistrationForm()
    return render(request, "accounts/register.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("app:dashboard")
    next_url = _safe_next(
        request, request.GET.get("next") or request.POST.get("next") or ""
    )
    form = EmailAuthenticationForm(request, data=request.POST if request.method == "POST" else None)

    if request.method == "POST":
        email = (request.POST.get("username") or "").strip()
        key = _throttle_key(request, email)
        attempts = cache.get(key, 0)
        if attempts >= MAX_LOGIN_ATTEMPTS:
            messages.error(request, "Juda ko'p urinish. 15 daqiqadan so'ng qayta urinib ko'ring.")
            return render(request, "accounts/login.html", {"form": form, "next": next_url}, status=429)

        if form.is_valid():
            cache.delete(key)
            user = form.get_user()
            login(request, user)
            user.last_seen_at = timezone.now()
            user.save(update_fields=["last_seen_at"])
            audit_log(actor=user, action="account.login", obj=user, request=request)
            return redirect(next_url or reverse("app:dashboard"))
        cache.set(key, attempts + 1, LOGIN_LOCK_SECONDS)

    return render(request, "accounts/login.html", {"form": form, "next": next_url})


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        audit_log(actor=request.user, action="account.logout", obj=request.user, request=request)
    logout(request)
    messages.info(request, "Tizimdan chiqdingiz.")
    return redirect("public:home")


@login_required
def profile(request):
    if request.method == "POST":
        old_email = request.user.email
        old_phone = request.user.phone
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            user = form.save(commit=False)
            email_changed = user.email != old_email
            if email_changed:
                user.email_verified = False
            if (user.phone or "") != (old_phone or ""):
                # Yangi raqam hali tasdiqlanmagan.
                user.phone_verified = False
            user.save()
            if email_changed:
                try:
                    send_email_verification(user, request)
                    messages.info(request, "Yangi pochtaga tasdiqlash havolasi yuborildi.")
                except Exception:  # noqa: BLE001
                    logger.exception("Tasdiqlash xatini yuborishda xatolik")
                    messages.warning(request, "Tasdiqlash xatini yuborib bo'lmadi.")
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="account.profile_update",
                obj=request.user,
                request=request,
            )
            messages.success(request, "Profil yangilandi.")
            return redirect("accounts:profile")
    else:
        form = ProfileForm(instance=request.user)
    return render(
        request,
        "accounts/profile.html",
        {
            "form": form,
            "phone_code_ttl_minutes": 10,
        },
    )


def verify_email(request, token):
    user = read_email_token(token)
    if user is None:
        messages.error(request, "Tasdiqlash havolasi yaroqsiz yoki muddati tugagan.")
        return redirect("accounts:login" if not request.user.is_authenticated else "accounts:profile")
    if user.email_verified:
        messages.info(request, "Elektron pochta allaqachon tasdiqlangan.")
    else:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        audit_log(
            workspace=getattr(request, "workspace", None),
            actor=user,
            action="account.email_verified",
            obj=user,
            request=request,
        )
        messages.success(request, "Elektron pochta tasdiqlandi.")
    if not request.user.is_authenticated:
        return redirect("accounts:login")
    return redirect("accounts:profile")


@login_required
@require_POST
def resend_email_verification(request):
    if request.user.email_verified:
        messages.info(request, "Elektron pochta allaqachon tasdiqlangan.")
        return redirect("accounts:profile")
    key = f"email-verify-sent:{request.user.pk}"
    if cache.get(key):
        messages.warning(request, "Xat yuborilgan. Iltimos, 1 daqiqadan so'ng qayta so'rang.")
        return redirect("accounts:profile")
    try:
        send_email_verification(request.user, request)
        cache.set(key, True, 60)
        messages.success(request, "Tasdiqlash havolasi yuborildi.")
    except Exception:  # noqa: BLE001
        logger.exception("Tasdiqlash xatini yuborishda xatolik")
        messages.error(request, "Xatni yuborib bo'lmadi. Keyinroq qayta urinib ko'ring.")
    return redirect("accounts:profile")


@login_required
@require_POST
def send_phone_verification(request):
    if request.user.phone_verified:
        messages.info(request, "Telefon raqami allaqachon tasdiqlangan.")
        return redirect("accounts:profile")
    try:
        send_phone_code(request.user)
        messages.success(request, "Tasdiqlash kodi SMS orqali yuborildi.")
    except Exception as exc:  # noqa: BLE001
        logger.warning("SMS yuborishda xatolik: %s", exc)
        messages.error(request, f"Kod yuborib bo'lmadi: {exc}")
    return redirect("accounts:profile")


class ThrottledPasswordResetView(PasswordResetView):
    def post(self, request, *args, **kwargs):
        if _rate_limited(
            f"password-reset:{client_ip(request)}", MAX_PASSWORD_RESET_ATTEMPTS
        ):
            return HttpResponse(
                "Juda ko'p parol tiklash urinishi. Keyinroq qayta urinib ko'ring.",
                status=429,
                content_type="text/plain; charset=utf-8",
            )
        return super().post(request, *args, **kwargs)


@login_required
def password_change(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        audit_log(
            workspace=request.workspace,
            actor=user,
            action="account.password_change",
            obj=user,
            request=request,
        )
        messages.success(request, "Parol yangilandi.")
        return redirect("accounts:profile")
    return render(
        request,
        "accounts/password_change.html",
        {"form": form},
    )


@login_required
def sessions_view(request):
    current_key = request.session.session_key
    items = []
    for session in Session.objects.filter(expire_date__gt=timezone.now()):
        data = session.get_decoded()
        if data.get("_auth_user_id") != str(request.user.pk):
            continue
        items.append(
            {
                "key": session.session_key,
                "expire_date": session.expire_date,
                "current": session.session_key == current_key,
            }
        )
    items.sort(key=lambda item: item["expire_date"], reverse=True)
    return render(request, "accounts/sessions.html", {"sessions": items})


@login_required
@require_POST
def revoke_session(request, session_key):
    if session_key == request.session.session_key:
        messages.warning(request, "Joriy sessiyani bu yerdan yakunlab bo'lmaydi.")
        return redirect("accounts:sessions")
    session = Session.objects.filter(session_key=session_key).first()
    if session is None or session.get_decoded().get("_auth_user_id") != str(
        request.user.pk
    ):
        raise Http404
    session.delete()
    messages.success(request, "Sessiya yakunlandi.")
    return redirect("accounts:sessions")


@login_required
@require_POST
def revoke_other_sessions(request):
    current_key = request.session.session_key
    for session in Session.objects.filter(expire_date__gt=timezone.now()):
        if session.session_key == current_key:
            continue
        if session.get_decoded().get("_auth_user_id") == str(request.user.pk):
            session.delete()
    messages.success(request, "Boshqa qurilmalardagi sessiyalar yakunlandi.")
    return redirect("accounts:sessions")


@login_required
def export_data(request):
    from apps.contacts.models import Contact
    from apps.orders.models import Order
    from apps.workspaces.models import WorkspaceMembership

    memberships = (
        WorkspaceMembership.objects.filter(user=request.user)
        .select_related("workspace")
        .order_by("workspace__name")
    )
    workspace_ids = [membership.workspace_id for membership in memberships]
    payload = {
        "user": {
            "email": request.user.email,
            "full_name": request.user.full_name,
            "phone": request.user.phone,
            "date_joined": request.user.date_joined.isoformat(),
        },
        "workspaces": [
            {
                "id": str(membership.workspace_id),
                "name": membership.workspace.name,
                "role": membership.role,
            }
            for membership in memberships
        ],
        "contacts": list(
            Contact.objects.filter(workspace_id__in=workspace_ids).values(
                "workspace_id",
                "name",
                "username",
                "phone",
                "email",
                "created_at",
            )
        ),
        "orders": list(
            Order.objects.filter(workspace_id__in=workspace_ids).values(
                "workspace_id",
                "number",
                "status",
                "total",
                "currency",
                "created_at",
            )
        ),
    }
    response = JsonResponse(
        payload, json_dumps_params={"ensure_ascii": False, "indent": 2}
    )
    response["Content-Disposition"] = 'attachment; filename="zenvio-export.json"'
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="account.data_export",
        obj=request.user,
        request=request,
    )
    return response


@login_required
@require_POST
def delete_account(request):
    if not request.user.check_password(request.POST.get("password", "")):
        messages.error(request, "Parol noto'g'ri. Hisob o'chirilmadi.")
        return redirect("accounts:profile")
    if request.POST.get("confirm") != "DELETE":
        messages.error(request, "Tasdiqlash uchun DELETE so'zini kiriting.")
        return redirect("accounts:profile")
    user = request.user
    audit_log(
        workspace=request.workspace,
        actor=user,
        action="account.delete",
        obj=user,
        message="Foydalanuvchi hisobini o'chirdi.",
        request=request,
    )
    owned_ids = list(user.owned_workspaces.values_list("id", flat=True))
    logout(request)
    with transaction.atomic():
        from apps.workspaces.models import Workspace

        Workspace.objects.filter(id__in=owned_ids).delete()
        user.delete()
    messages.info(request, "Hisob va unga tegishli ma'lumotlar o'chirildi.")
    return redirect("public:home")


@login_required
@require_POST
def confirm_phone_verification(request):
    ok, message = check_phone_code(request.user, request.POST.get("code", ""))
    if ok:
        audit_log(
            workspace=getattr(request, "workspace", None),
            actor=request.user,
            action="account.phone_verified",
            obj=request.user,
            request=request,
        )
        messages.success(request, message)
    else:
        messages.error(request, message)
    return redirect("accounts:profile")
