import logging
import re
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger("zenvio")


def sanitize_channel_error(value, *secrets_to_hide):
    text = str(value)
    for secret in secrets_to_hide:
        if secret:
            text = text.replace(str(secret), "***")
    # URL query parametrlaridagi maxfiy qiymatlar (requests xatolarida to'liq URL
    # chiqadi) foydalanuvchiga yoki logga tushmasligi kerak.
    text = re.sub(
        r"(?i)((?:access_token|client_secret|fb_exchange_token|code)=)[^&\s'\"]+",
        r"\1***",
        text,
    )
    text = re.sub(r"(?i)(/bot)[^/\s]+", r"\1***", text)
    return text


def _json_or_empty(response):
    """Provayder JSON bo'lmagan javob (masalan, HTML 502) qaytarsa ham yiqilmaslik."""
    if not response.content:
        return {}
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def graph_url(path=""):
    base = f"https://graph.facebook.com/{settings.META_GRAPH_VERSION}"
    return f"{base}/{path.lstrip('/')}" if path else base


def telegram_call(token, method, payload=None, timeout=10):
    url = f"{settings.TELEGRAM_API_BASE.rstrip('/')}/bot{token}/{method}"
    try:
        response = requests.post(url, json=payload or {}, timeout=timeout)
    except requests.RequestException as exc:
        raise RuntimeError(sanitize_channel_error(exc, token)) from None
    data = _json_or_empty(response)
    if not response.ok or not data.get("ok"):
        description = data.get("description") or f"HTTP {response.status_code}"
        raise RuntimeError(sanitize_channel_error(description, token))
    return data.get("result")


def validate_telegram_token(token):
    try:
        bot = telegram_call(token, "getMe")
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    return True, bot


def set_telegram_webhook(token, url, secret):
    return telegram_call(
        token,
        "setWebhook",
        {
            "url": url,
            "secret_token": secret,
            "allowed_updates": ["message", "edited_message"],
            "drop_pending_updates": False,
        },
    )


def delete_telegram_webhook(token):
    try:
        return telegram_call(token, "deleteWebhook", {"drop_pending_updates": False})
    except Exception:  # noqa: BLE001
        logger.exception("Telegram webhook o'chirishda xatolik")
        return None


def instagram_oauth_url(state):
    if not settings.META_APP_ID or not settings.META_APP_SECRET:
        raise RuntimeError("META_APP_ID yoki META_APP_SECRET sozlanmagan.")
    params = {
        "client_id": settings.META_APP_ID,
        "redirect_uri": settings.META_REDIRECT_URI,
        "state": state,
        "response_type": "code",
        "scope": ",".join(settings.META_OAUTH_SCOPES),
    }
    return f"https://www.facebook.com/{settings.META_GRAPH_VERSION}/dialog/oauth?{urlencode(params)}"


_GRAPH_SECRET_PARAMS = ("access_token", "client_secret", "fb_exchange_token", "code")


def _graph_get(path, params, timeout=20):
    secrets_to_hide = [params.get(key, "") for key in _GRAPH_SECRET_PARAMS]
    try:
        response = requests.get(graph_url(path), params=params, timeout=timeout)
    except requests.RequestException as exc:
        raise RuntimeError(sanitize_channel_error(exc, *secrets_to_hide)) from None
    data = _json_or_empty(response)
    if not response.ok or "error" in data:
        error = data.get("error") or {}
        if not isinstance(error, dict):
            error = {"message": str(error)}
        raise RuntimeError(
            sanitize_channel_error(
                error.get("message") or f"HTTP {response.status_code}",
                *secrets_to_hide,
            )
        )
    return data


def validate_instagram_token(external_id, token):
    return _graph_get(
        str(external_id),
        {"fields": "username", "access_token": token},
        timeout=15,
    )


def exchange_instagram_code(code):
    data = _graph_get(
        "oauth/access_token",
        {
            "client_id": settings.META_APP_ID,
            "client_secret": settings.META_APP_SECRET,
            "redirect_uri": settings.META_REDIRECT_URI,
            "code": code,
        },
    )
    return data.get("access_token", "")


def get_long_lived_token(token):
    data = _graph_get(
        "oauth/access_token",
        {
            "grant_type": "fb_exchange_token",
            "client_id": settings.META_APP_ID,
            "client_secret": settings.META_APP_SECRET,
            "fb_exchange_token": token,
        },
    )
    expires_in = int(data.get("expires_in") or 0)
    expires_at = None
    if expires_in:
        from datetime import timedelta

        expires_at = timezone.now() + timedelta(seconds=expires_in)
    return data.get("access_token", ""), expires_at


def get_meta_user_id(user_token):
    data = _graph_get("me", {"fields": "id", "access_token": user_token}, timeout=15)
    return str(data.get("id", ""))


def fetch_instagram_accounts(user_token):
    data = _graph_get(
        "me/accounts",
        {
            "access_token": user_token,
            "fields": "id,name,access_token,instagram_business_account{id,username}",
        },
    )
    accounts = []
    for page in data.get("data", []):
        instagram = page.get("instagram_business_account") or {}
        if not instagram.get("id") or not page.get("access_token"):
            continue
        accounts.append(
            {
                "page_id": str(page.get("id", "")),
                "page_name": page.get("name", ""),
                "page_token": page.get("access_token", ""),
                "instagram_id": str(instagram.get("id", "")),
                "username": instagram.get("username", ""),
            }
        )
    return accounts


def refresh_instagram_token(token):
    return get_long_lived_token(token)


def revoke_instagram_access(token):
    try:
        response = requests.delete(
            graph_url("me/permissions"), params={"access_token": token}, timeout=15
        )
        return response.ok
    except Exception:  # noqa: BLE001
        logger.exception("Instagram ruxsatlarini bekor qilishda xatolik")
        return False


def send_channel_message(channel, external_chat_id, text):
    """Xabar yuboradi. Natija: dict(ok, external_id, error, simulated)."""
    token = channel.get_token()
    if channel.kind == "telegram":
        if not token or token.startswith("test"):
            if settings.DEBUG:
                return {
                    "ok": True,
                    "external_id": "",
                    "error": "",
                    "simulated": True,
                }
            return {
                "ok": False,
                "external_id": "",
                "error": "Telegram tokeni sozlanmagan.",
                "simulated": False,
            }
        try:
            result = telegram_call(
                token,
                "sendMessage",
                {"chat_id": external_chat_id, "text": text},
            )
            return {
                "ok": True,
                "external_id": str(result.get("message_id", "")),
                "error": "",
                "simulated": False,
            }
        except Exception as exc:  # noqa: BLE001
            error = sanitize_channel_error(exc, token)
            logger.warning("Telegram xabar yuborishda xatolik: %s", error)
            return {"ok": False, "external_id": "", "error": error[:500], "simulated": False}

    if channel.kind == "instagram":
        if not token:
            if settings.DEBUG:
                return {"ok": True, "external_id": "", "error": "", "simulated": True}
            return {
                "ok": False,
                "external_id": "",
                "error": "Instagram access tokeni sozlanmagan.",
                "simulated": False,
            }
        try:
            if channel.token_is_expired:
                raise RuntimeError("Instagram access tokeni muddati tugagan.")
            sender_id = channel.external_id
            if not sender_id:
                raise RuntimeError("Instagram biznes akkaunt ID sozlanmagan.")
            url = graph_url(f"{sender_id}/messages")
            response = requests.post(
                url,
                params={"access_token": token},
                json={
                    "recipient": {"id": external_chat_id},
                    "message": {"text": text},
                    "messaging_type": "RESPONSE",
                },
                timeout=settings.AI_REQUEST_TIMEOUT,
            )
            data = _json_or_empty(response)
            if not response.ok or "error" in data:
                error = data.get("error") or {}
                message = error.get("message") if isinstance(error, dict) else str(error)
                raise RuntimeError(message or f"Meta API xatosi (HTTP {response.status_code})")
            return {
                "ok": True,
                "external_id": str(data.get("message_id", "")),
                "error": "",
                "simulated": False,
            }
        except Exception as exc:  # noqa: BLE001
            error = sanitize_channel_error(exc, token)
            logger.warning("Instagram xabar yuborishda xatolik: %s", error)
            return {"ok": False, "external_id": "", "error": error[:500], "simulated": False}

    return {"ok": False, "external_id": "", "error": "Noma'lum kanal turi", "simulated": False}
