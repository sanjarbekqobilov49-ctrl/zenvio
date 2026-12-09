import logging

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger("zenvio")

ESKIZ_BASE = "https://notify.eskiz.uz/api"


class SMSConfigError(RuntimeError):
    pass


def normalize_phone(raw):
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    if len(digits) == 9:
        digits = "998" + digits
    elif len(digits) == 10 and digits.startswith("0"):
        digits = "998" + digits[1:]
    return digits


def _eskiz_token():
    cache_key = "eskiz:token"
    token = cache.get(cache_key)
    if token:
        return token
    if not settings.ESKIZ_EMAIL or not settings.ESKIZ_PASSWORD:
        raise SMSConfigError("ESKIZ_EMAIL/ESKIZ_PASSWORD sozlanmagan.")
    response = requests.post(
        f"{ESKIZ_BASE}/auth/login",
        json={"email": settings.ESKIZ_EMAIL, "password": settings.ESKIZ_PASSWORD},
        timeout=15,
    )
    data = response.json() if response.content else {}
    token = (data.get("data") or {}).get("token")
    if not response.ok or not token:
        raise SMSConfigError(data.get("message") or "Eskiz avtorizatsiyasi amalga oshmadi.")
    cache.set(cache_key, token, 60 * 60 * 20)
    return token


def send_sms(phone, message):
    phone = normalize_phone(phone)
    if len(phone) != 12:
        raise SMSConfigError("Telefon raqami noto'g'ri.")
    provider = settings.SMS_PROVIDER
    if provider == "eskiz":
        token = _eskiz_token()
        response = requests.post(
            f"{ESKIZ_BASE}/message/sms/send",
            headers={"Authorization": f"Bearer {token}"},
            data={
                "mobile_phone": phone,
                "message": message,
                "from": settings.ESKIZ_FROM,
            },
            timeout=20,
        )
        data = response.json() if response.content else {}
        if not response.ok or data.get("status") == "error":
            raise SMSConfigError(data.get("message") or "SMS yuborilmadi.")
        return True
    # Bo'sh provayder faqat DEBUG rejimida konsolga yoziladi. Productionda
    # SMS_PROVIDER sozlanmagan bo'lsa, tasdiqlash kodi logga tushmasligi va
    # foydalanuvchiga "yuborildi" deb noto'g'ri xabar berilmasligi kerak.
    if provider == "console" or (provider == "" and settings.DEBUG):
        logger.info("SMS (console): %s -> %s", phone, message)
        return True
    if provider == "":
        raise SMSConfigError("SMS provayderi sozlanmagan (SMS_PROVIDER).")
    raise SMSConfigError(f"Noma'lum SMS_PROVIDER: {provider or 'bo`sh'}")
