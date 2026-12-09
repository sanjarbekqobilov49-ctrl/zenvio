import base64
import hashlib
import hmac
import logging
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit.models import WebhookEvent

from .models import Payment
from .services import activate_paid_payment, deactivate_paid_payment

logger = logging.getLogger("zenvio")

CLICK_SUCCESS = 0
CLICK_SIGN_ERROR = -1
CLICK_AMOUNT_ERROR = -2
CLICK_ACTION_ERROR = -3
CLICK_ALREADY_PAID = -4
CLICK_TRANSACTION_ERROR = -6
CLICK_FAILED = -7
CLICK_TRANSACTION_CANCELLED = -9

# Bekor qilingan/qaytarilgan to'lovni qayta tasdiqlab bo'lmaydi.
CLOSED_PAYMENT_STATUSES = (
    Payment.Status.CANCELED,
    Payment.Status.FAILED,
    Payment.Status.REFUNDED,
)


class ProviderConfigError(RuntimeError):
    pass


def click_checkout_url(payment):
    if not (settings.CLICK_SERVICE_ID and settings.CLICK_MERCHANT_ID):
        return ""
    params = {
        "service_id": settings.CLICK_SERVICE_ID,
        "merchant_id": settings.CLICK_MERCHANT_ID,
        "amount": f"{payment.amount:.2f}",
        "transaction_param": payment.provider_txn_id,
        "return_url": f"{settings.APP_BASE_URL.rstrip('/')}/app/billing/",
    }
    return f"https://my.click.uz/services/pay?{urlencode(params)}"


def payme_checkout_url(payment):
    if not settings.PAYME_MERCHANT_ID:
        return ""
    amount_tiyin = int((payment.amount * Decimal("100")).to_integral_value())
    raw = (
        f"m={settings.PAYME_MERCHANT_ID};"
        f"ac.order_id={payment.provider_txn_id};"
        f"a={amount_tiyin};l=uz"
    )
    encoded = base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")
    return f"https://checkout.paycom.uz/{encoded}"


def checkout_url(payment):
    if payment.provider == "click":
        return click_checkout_url(payment)
    if payment.provider == "payme":
        return payme_checkout_url(payment)
    return ""


def _decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _payment_by_txn(txn_id, provider=None):
    queryset = Payment.objects.select_for_update().filter(provider_txn_id=str(txn_id))
    if provider:
        queryset = queryset.filter(provider=provider)
    return queryset.first()


def _record_event(provider, event_id, payload, detail=""):
    event, created = WebhookEvent.objects.get_or_create(
        provider=provider,
        event_id=event_id[:160],
        defaults={"payload": payload, "status": WebhookEvent.Status.RECEIVED},
    )
    if not created and event.status == WebhookEvent.Status.PROCESSED:
        return event, False
    if detail:
        event.detail = detail[:500]
    event.status = WebhookEvent.Status.PROCESSED
    event.processed_at = timezone.now()
    event.save(update_fields=["status", "detail", "processed_at"])
    return event, created


def _validate_amount(payment, amount):
    if payment.amount != amount or payment.currency.upper() != "UZS":
        return False
    return True


def handle_click(request, data):
    """Click Prepare/Complete webhook protokoli."""
    if not settings.CLICK_SECRET_KEY:
        raise ProviderConfigError("CLICK_SECRET_KEY sozlanmagan.")

    click_trans_id = str(data.get("click_trans_id", ""))
    service_id = str(data.get("service_id", ""))
    merchant_trans_id = str(data.get("merchant_trans_id", ""))
    amount_raw = str(data.get("amount", ""))
    action_raw = str(data.get("action", ""))
    sign_time = str(data.get("sign_time", ""))
    sign_string = str(data.get("sign_string", ""))
    merchant_prepare_id = str(data.get("merchant_prepare_id", ""))
    try:
        click_error = int(data.get("error", 0) or 0)
    except (TypeError, ValueError):
        return {"error": CLICK_ACTION_ERROR, "error_note": "Error maydoni noto'g'ri."}

    if not all([click_trans_id, merchant_trans_id, amount_raw, action_raw, sign_time]):
        return {"error": CLICK_ACTION_ERROR, "error_note": "Majburiy maydonlar yo'q."}

    if settings.CLICK_SERVICE_ID and service_id != str(settings.CLICK_SERVICE_ID):
        return {"error": CLICK_SIGN_ERROR, "error_note": "Service ID mos emas."}

    try:
        action = int(action_raw)
    except (TypeError, ValueError):
        return {"error": CLICK_ACTION_ERROR, "error_note": "Action noto'g'ri."}

    sign_parts = [
        click_trans_id,
        service_id,
        settings.CLICK_SECRET_KEY,
        merchant_trans_id,
    ]
    if action == 1:
        sign_parts.append(merchant_prepare_id)
    sign_parts.extend([amount_raw, action_raw, sign_time])
    expected = hashlib.md5("".join(sign_parts).encode("utf-8")).hexdigest()
    if not sign_string or not hmac.compare_digest(expected, sign_string):
        return {"error": CLICK_SIGN_ERROR, "error_note": "Imzo noto'g'ri."}

    amount = _decimal(amount_raw)
    with transaction.atomic():
        payment = _payment_by_txn(merchant_trans_id)
        if payment is None:
            return {
                "error": CLICK_TRANSACTION_ERROR,
                "error_note": "Tranzaksiya topilmadi.",
                "click_trans_id": click_trans_id,
                "merchant_trans_id": merchant_trans_id,
            }
        if amount is None or not _validate_amount(payment, amount):
            return {
                "error": CLICK_AMOUNT_ERROR,
                "error_note": "Summa yoki valyuta mos emas.",
                "click_trans_id": click_trans_id,
                "merchant_trans_id": merchant_trans_id,
            }

        if payment.status in CLOSED_PAYMENT_STATUSES and not (
            action == 1 and click_error < 0
        ):
            return {
                "error": CLICK_TRANSACTION_CANCELLED,
                "error_note": "Tranzaksiya bekor qilingan.",
                "click_trans_id": click_trans_id,
                "merchant_trans_id": merchant_trans_id,
            }

        if action == 0:
            if payment.status == Payment.Status.SUCCEEDED:
                return {
                    "error": CLICK_ALREADY_PAID,
                    "error_note": "To'lov allaqachon amalga oshirilgan.",
                    "click_trans_id": click_trans_id,
                    "merchant_trans_id": merchant_trans_id,
                }
            payment.provider = "click"
            payment.provider_ref = click_trans_id
            payment.save(update_fields=["provider", "provider_ref"])
            _record_event(
                "payment:click",
                f"prepare:{click_trans_id}",
                data,
                "To'lov tekshirildi.",
            )
            return {
                "error": CLICK_SUCCESS,
                "error_note": "Success",
                "click_trans_id": click_trans_id,
                "merchant_trans_id": merchant_trans_id,
                "merchant_prepare_id": str(payment.pk),
            }

        if action == 1:
            if merchant_prepare_id != str(payment.pk):
                return {
                    "error": CLICK_TRANSACTION_ERROR,
                    "error_note": "Prepare ID mos emas.",
                    "click_trans_id": click_trans_id,
                    "merchant_trans_id": merchant_trans_id,
                }
            if payment.provider_ref and payment.provider_ref != click_trans_id:
                return {
                    "error": CLICK_TRANSACTION_ERROR,
                    "error_note": "Click tranzaksiya ID mos emas.",
                    "click_trans_id": click_trans_id,
                    "merchant_trans_id": merchant_trans_id,
                }
            if click_error < 0 and payment.status in CLOSED_PAYMENT_STATUSES:
                # Bekor qilish takroran kelgan: holat allaqachon yopilgan.
                return {
                    "error": CLICK_SUCCESS,
                    "error_note": "Success",
                    "click_trans_id": click_trans_id,
                    "merchant_trans_id": merchant_trans_id,
                    "merchant_confirm_id": str(payment.pk),
                }
            if click_error < 0:
                was_paid = payment.status == Payment.Status.SUCCEEDED
                payment.status = (
                    Payment.Status.REFUNDED if was_paid else Payment.Status.CANCELED
                )
                payment.save(update_fields=["status"])
                if was_paid:
                    deactivate_paid_payment(payment, "Click to'lovi bekor qilindi.")
                _record_event(
                    "payment:click",
                    f"cancel:{click_trans_id}",
                    data,
                    "To'lov bekor qilindi.",
                )
                return {
                    "error": CLICK_SUCCESS,
                    "error_note": "Success",
                    "click_trans_id": click_trans_id,
                    "merchant_trans_id": merchant_trans_id,
                    "merchant_confirm_id": str(payment.pk),
                }

            if payment.provider != "click" or payment.provider_ref != click_trans_id:
                payment.provider = "click"
                payment.provider_ref = click_trans_id
                payment.save(update_fields=["provider", "provider_ref"])
            activate_paid_payment(payment)
            _record_event(
                "payment:click",
                f"complete:{click_trans_id}",
                data,
                "To'lov tasdiqlandi.",
            )
            return {
                "error": CLICK_SUCCESS,
                "error_note": "Success",
                "click_trans_id": click_trans_id,
                "merchant_trans_id": merchant_trans_id,
                "merchant_confirm_id": str(payment.pk),
            }

    return {"error": CLICK_ACTION_ERROR, "error_note": "Action qo'llanmaydi."}


PAYME_ERRORS = {
    "parse": (-32700, "Parse error"),
    "request": (-32600, "Invalid request"),
    "method": (-32601, "Method not found"),
    "auth": (-32504, "Insufficient privilege"),
    "amount": (-31001, "Amount mismatch"),
    "order": (-31050, "Order not found"),
    "order_paid": (-31051, "Order already paid"),
    "txn": (-31008, "Transaction not found"),
    "cannot_perform": (-31003, "Cannot perform operation"),
    "cannot_cancel": (-31007, "Cannot cancel transaction"),
}


def _payme_error(request_id, code, message, data=None):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message, "data": data or ""},
    }


def _payme_result(request_id, result):
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _payme_authorized(request):
    if not settings.PAYME_MERCHANT_KEY:
        return False
    header = request.headers.get("Authorization", "")
    if not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:]).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    login, _, key = decoded.partition(":")
    return login.lower() == "paycom" and hmac.compare_digest(
        key, settings.PAYME_MERCHANT_KEY
    )


def _payme_payment_for(payment_id):
    return (
        Payment.objects.select_for_update()
        .filter(provider="payme", provider_ref=str(payment_id))
        .first()
    )


def _payme_state(payment):
    if payment.status == Payment.Status.SUCCEEDED:
        return 2
    if payment.status in (Payment.Status.CANCELED, Payment.Status.FAILED):
        return -1
    if payment.status == Payment.Status.REFUNDED:
        return -2
    return 1


def _payme_time(payment, field):
    value = (payment.payload or {}).get(field)
    return int(value) if value is not None else 0


def _payme_transaction(payment):
    payload = payment.payload or {}
    amount_tiyin = int((payment.amount * Decimal("100")).to_integral_value())
    stored_amount = payload.get("payme_amount")
    if stored_amount is not None:
        try:
            amount_tiyin = int(stored_amount)
        except (TypeError, ValueError):
            pass
    return {
        "id": payment.provider_ref,
        "time": _payme_time(payment, "payme_create_time") or _payme_time(payment, "payme_time"),
        "amount": amount_tiyin,
        "account": {"order_id": payment.provider_txn_id},
        "create_time": _payme_time(payment, "payme_create_time"),
        "perform_time": _payme_time(payment, "payme_perform_time"),
        "cancel_time": _payme_time(payment, "payme_cancel_time"),
        "transaction": payment.provider_ref,
        "state": _payme_state(payment),
        "reason": payload.get("payme_reason"),
    }


def _payme_order_id(params):
    account = params.get("account") or {}
    return str(
        account.get("order_id")
        or account.get("merchant_trans_id")
        or params.get("order_id")
        or ""
    )


def _payme_amount_matches(payment, amount):
    expected = (payment.amount * Decimal("100")).quantize(Decimal("1"))
    return (
        payment.currency.upper() == "UZS"
        and _decimal(amount) is not None
        and _decimal(amount) == expected
    )


def _payme_check_perform(params):
    payment = Payment.objects.select_for_update().filter(
        provider_txn_id=_payme_order_id(params)
    ).first()
    if payment is None:
        return None
    if not _payme_amount_matches(payment, params.get("amount")):
        return "amount"
    if payment.status == Payment.Status.SUCCEEDED:
        return "order_paid"
    return payment


def _handle_payme_method(request, method, params):
    if method == "CheckPerformTransaction":
        found = _payme_check_perform(params)
        if found is None:
            return "error", PAYME_ERRORS["order"]
        if found == "amount":
            return "error", PAYME_ERRORS["amount"]
        if found == "order_paid":
            return "error", PAYME_ERRORS["order_paid"]
        return "result", {"allow": True}

    if method == "CreateTransaction":
        payment = Payment.objects.select_for_update().filter(
            provider_txn_id=_payme_order_id(params)
        ).first()
        if payment is None:
            return "error", PAYME_ERRORS["order"]
        if not _payme_amount_matches(payment, params.get("amount")):
            return "error", PAYME_ERRORS["amount"]
        transaction_id = str(params.get("id", ""))
        if payment.provider_ref:
            if payment.provider_ref != transaction_id:
                return "error", PAYME_ERRORS["txn"]
            return "result", {
                "create_time": _payme_time(payment, "payme_create_time"),
                "transaction": payment.provider_ref,
                "state": _payme_state(payment),
            }
        if payment.status == Payment.Status.SUCCEEDED:
            return "result", {
                "create_time": _payme_time(payment, "payme_create_time"),
                "transaction": payment.provider_ref,
                "state": 2,
            }
        if payment.status != Payment.Status.PENDING:
            return "error", PAYME_ERRORS["cannot_perform"]

        create_time = int(params.get("time") or timezone.now().timestamp() * 1000)
        payload = dict(payment.payload or {})
        payload["payme_create_time"] = create_time
        payload["payme_time"] = create_time
        payload["payme_amount"] = params.get("amount")
        payment.provider = "payme"
        payment.provider_ref = transaction_id
        payment.payload = payload
        payment.save(update_fields=["provider", "provider_ref", "payload"])
        _record_event(
            "payment:payme",
            f"create:{transaction_id}",
            params,
            "Payme tranzaksiyasi yaratildi.",
        )
        return "result", {
            "create_time": create_time,
            "transaction": transaction_id,
            "state": 1,
        }

    if method == "PerformTransaction":
        payment = _payme_payment_for(params.get("id", ""))
        if payment is None:
            return "error", PAYME_ERRORS["txn"]
        if payment.status in (Payment.Status.CANCELED, Payment.Status.FAILED, Payment.Status.REFUNDED):
            return "error", PAYME_ERRORS["cannot_perform"]
        if payment.status != Payment.Status.SUCCEEDED:
            activate_paid_payment(payment)
            payment.refresh_from_db()
            payload = dict(payment.payload or {})
            payload["payme_perform_time"] = int(timezone.now().timestamp() * 1000)
            payment.payload = payload
            payment.save(update_fields=["payload"])
        _record_event(
            "payment:payme",
            f"perform:{payment.provider_ref}",
            params,
            "To'lov tasdiqlandi.",
        )
        return "result", {
            "perform_time": _payme_time(payment, "payme_perform_time"),
            "transaction": payment.provider_ref,
            "state": _payme_state(payment),
        }

    if method == "CancelTransaction":
        payment = _payme_payment_for(params.get("id", ""))
        if payment is None:
            return "error", PAYME_ERRORS["txn"]
        previous_status = payment.status
        if previous_status in (Payment.Status.CANCELED, Payment.Status.REFUNDED) and (
            (payment.payload or {}).get("payme_cancel_time")
        ):
            # Takroriy CancelTransaction: Payme bir xil cancel_time kutadi.
            return "result", _payme_transaction(payment)
        payload = dict(payment.payload or {})
        try:
            payload["payme_reason"] = int(params.get("reason") or 0)
        except (TypeError, ValueError):
            payload["payme_reason"] = 0
        payload["payme_cancel_time"] = int(timezone.now().timestamp() * 1000)
        if previous_status == Payment.Status.SUCCEEDED:
            payment.status = Payment.Status.REFUNDED
        elif previous_status not in (Payment.Status.CANCELED, Payment.Status.REFUNDED):
            payment.status = Payment.Status.CANCELED
        payment.payload = payload
        payment.save(update_fields=["status", "payload"])
        if previous_status == Payment.Status.SUCCEEDED:
            deactivate_paid_payment(payment, "Payme to'lovi bekor qilindi.")
        _record_event(
            "payment:payme",
            f"cancel:{payment.provider_ref}",
            params,
            f"To'lov bekor qilindi ({previous_status}).",
        )
        return "result", _payme_transaction(payment)

    if method == "CheckTransaction":
        payment = _payme_payment_for(params.get("id", ""))
        if payment is None:
            return "error", PAYME_ERRORS["txn"]
        return "result", _payme_transaction(payment)

    if method == "GetStatement":
        def _as_dt(value):
            try:
                return datetime.fromtimestamp(int(value) / 1000, tz=dt_timezone.utc)
            except (TypeError, ValueError, OverflowError):
                return None

        def _as_ms(value):
            try:
                return int(value)
            except (TypeError, ValueError):
                return None

        start_ms = _as_ms(params.get("from"))
        end_ms = _as_ms(params.get("to"))
        queryset = Payment.objects.filter(
            provider="payme", provider_ref__gt=""
        ).order_by("created_at")
        # Bazadagi created_at bo'yicha keng oraliq bilan oldindan filtrlaymiz,
        # aniq filtr esa Payme tranzaksiyasi yaratilgan vaqt (create_time) bo'yicha.
        start = _as_dt(start_ms - 86_400_000) if start_ms is not None else None
        if start is not None:
            queryset = queryset.filter(created_at__gte=start)
        end = _as_dt(end_ms) if end_ms is not None else None
        if end is not None:
            queryset = queryset.filter(created_at__lte=end)
        transactions = []
        for payment in queryset[:5000]:
            item = _payme_transaction(payment)
            if start_ms is not None and item["create_time"] < start_ms:
                continue
            if end_ms is not None and item["create_time"] > end_ms:
                continue
            transactions.append(item)
            if len(transactions) >= 1000:
                break
        return "result", {"transactions": transactions}

    return "error", PAYME_ERRORS["method"]


def handle_payme(request, payload):
    """Payme JSON-RPC standartiga mos webhook."""
    request_id = payload.get("id")
    method = payload.get("method", "")
    if not settings.PAYME_MERCHANT_KEY:
        raise ProviderConfigError("PAYME_MERCHANT_KEY sozlanmagan.")
    if not _payme_authorized(request):
        return _payme_error(request_id, *PAYME_ERRORS["auth"])

    params = payload.get("params") or {}
    try:
        with transaction.atomic():
            kind, data = _handle_payme_method(request, method, params)
    except Exception:  # noqa: BLE001
        logger.exception("Payme webhook xatosi")
        return _payme_error(request_id, *PAYME_ERRORS["cannot_perform"])

    if kind == "error":
        return _payme_error(request_id, *data)
    return _payme_result(request_id, data)
