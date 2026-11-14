import hashlib
import hmac
import secrets

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.core.mail import send_mail
from django.urls import reverse

from apps.core.sms import normalize_phone, send_sms

from .models import User

EMAIL_SALT = "zenvio.email.verify"
EMAIL_RESEND_SECONDS = 60
PHONE_CODE_TTL = 60 * 10
PHONE_MAX_ATTEMPTS = 5


def make_email_token(user):
    return signing.dumps(
        {"uid": user.pk, "email": user.email},
        salt=EMAIL_SALT,
        compress=True,
    )


def read_email_token(token):
    try:
        data = signing.loads(
            token,
            salt=EMAIL_SALT,
            max_age=settings.EMAIL_VERIFICATION_MAX_AGE,
        )
    except (signing.SignatureExpired, signing.BadSignature, ValueError):
        return None
    user = User.objects.filter(pk=data.get("uid")).first()
    if user is None or user.email != data.get("email"):
        return None
    return user


def send_email_verification(user, request):
    token = make_email_token(user)
    path = reverse("accounts:verify_email", args=[token])
    url = request.build_absolute_uri(path)
    send_mail(
        "Zenvio: elektron pochtani tasdiqlang",
        (
            f"Salom, {user.get_short_name()}!\n\n"
            "Zenvio hisobingizni faollashtirish uchun quyidagi havolani oching:\n"
            f"{url}\n\n"
            f"Havola {settings.EMAIL_VERIFICATION_MAX_AGE // 86400} kun amal qiladi. "
            "Agar bu so'rovni siz yubormagan bo'lsangiz, xatni e'tiborsiz qoldiring."
        ),
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )


def _code_digest(code):
    return hmac.new(
        str(settings.SECRET_KEY).encode("utf-8"),
        str(code).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _phone_cache_key(user):
    return f"phone-verify:{user.pk}"


def send_phone_code(user):
    phone = normalize_phone(user.phone)
    if len(phone) != 12:
        raise ValueError("Profilga to'g'ri telefon raqamini kiriting.")
    resend_key = f"phone-verify-sent:{user.pk}"
    if cache.get(resend_key):
        raise ValueError("Kod yuborilgan. Iltimos, 1 daqiqadan so'ng qayta so'rang.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    cache.set(
        _phone_cache_key(user),
        {"phone": phone, "digest": _code_digest(code), "attempts": 0},
        PHONE_CODE_TTL,
    )
    send_sms(phone, f"Zenvio tasdiqlash kodi: {code}. 10 daqiqa amal qiladi.")
    cache.set(resend_key, True, EMAIL_RESEND_SECONDS)
    return True


def check_phone_code(user, code):
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    payload = cache.get(_phone_cache_key(user))
    if not payload:
        return False, "Kod muddati tugagan. Qaytadan so'rang."
    if payload["phone"] != normalize_phone(user.phone):
        cache.delete(_phone_cache_key(user))
        return False, "Telefon raqami o'zgargan. Kodni qaytadan so'rang."
    if payload["attempts"] >= PHONE_MAX_ATTEMPTS:
        cache.delete(_phone_cache_key(user))
        return False, "Juda ko'p noto'g'ri urinish. Kodni qaytadan so'rang."
    if not hmac.compare_digest(payload["digest"], _code_digest(code)):
        payload["attempts"] += 1
        cache.set(_phone_cache_key(user), payload, PHONE_CODE_TTL)
        return False, "Kod noto'g'ri."
    cache.delete(_phone_cache_key(user))
    cache.delete(f"phone-verify-sent:{user.pk}")
    user.phone_verified = True
    user.save(update_fields=["phone_verified"])
    return True, "Telefon raqami tasdiqlandi."
