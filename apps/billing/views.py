import hashlib
import hmac
import json
import uuid
from datetime import timedelta

from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.core.permissions import role_required
from apps.core.services import audit_log, notify
from apps.workspaces.models import WorkspaceMembership

from .forms import PlanChoiceForm
from .models import Payment, Plan, PlanChange, Subscription
from .providers import (
    ProviderConfigError,
    _payme_error,
    PAYME_ERRORS,
    checkout_url,
    handle_click,
    handle_payme,
)
from .services import (
    activate_paid_payment,
    ai_quota,
    deactivate_paid_payment,
    period_days,
)


@role_required()
def billing_overview(request):
    workspace = request.workspace
    subscription = workspace.active_subscription
    payments = workspace.payments.select_related("subscription").order_by("-created_at")[:20]
    plans = Plan.objects.filter(is_active=True).order_by("sort_order", "price_monthly")
    pending_manual = (
        workspace.payments.filter(provider="manual", status=Payment.Status.PENDING)
        .select_related("subscription__plan")
        .order_by("-created_at")
        .first()
    )
    return render(
        request,
        "app/billing.html",
        {
            "subscription": subscription,
            "plan": subscription.plan if subscription else None,
            "plans": plans,
            "payments": payments,
            "quota": ai_quota(workspace),
            "plan_form": PlanChoiceForm(),
            "pending_manual": pending_manual,
            "can_manage": request.membership.is_manager,
        },
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def start_subscription(request):
    workspace = request.workspace
    form = PlanChoiceForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Tarifni tanlang.")
        return redirect("billing:overview")

    plan = form.cleaned_data["plan"]
    period = form.cleaned_data["period"]
    provider = form.cleaned_data.get("provider") or "manual"
    amount = plan.price_yearly if period == "yearly" else plan.price_monthly
    now = timezone.now()

    if provider == "click" and not all(
        [settings.CLICK_SECRET_KEY, settings.CLICK_SERVICE_ID, settings.CLICK_MERCHANT_ID]
    ):
        messages.error(request, "Click provayderi hali to'liq sozlanmagan.")
        return redirect("billing:overview")
    if provider == "payme" and not all(
        [settings.PAYME_MERCHANT_KEY, settings.PAYME_MERCHANT_ID]
    ):
        messages.error(request, "Payme provayderi hali to'liq sozlanmagan.")
        return redirect("billing:overview")

    is_free_plan = plan.price_monthly == 0 and plan.price_yearly == 0
    if amount <= 0 and not is_free_plan:
        messages.error(request, "Bu tarif uchun to'lov summasi noto'g'ri sozlangan.")
        return redirect("billing:overview")

    if is_free_plan:
        has_paid_subscription = Subscription.objects.filter(
            workspace=workspace,
            status__in=Subscription.ACTIVE_STATUSES,
            plan__price_monthly__gt=0,
        ).exists()
        if has_paid_subscription and request.POST.get("confirm_downgrade") != "1":
            messages.warning(
                request,
                "Faol pullik obuna bekor qilinadi. Davom etish uchun tasdiqlang.",
            )
            return redirect("billing:overview")
        old_subscription = (
            Subscription.objects.filter(
                workspace=workspace, status__in=Subscription.ACTIVE_STATUSES
            )
            .select_related("plan")
            .first()
        )
        Subscription.objects.filter(
            workspace=workspace, status__in=Subscription.ACTIVE_STATUSES
        ).update(status=Subscription.Status.CANCELED, canceled_at=now)
        new_subscription = Subscription.objects.create(
            workspace=workspace,
            plan=plan,
            status=Subscription.Status.ACTIVE,
            period=period,
            started_at=now,
            current_period_end=now + timedelta(days=period_days(period)),
        )
        PlanChange.objects.create(
            workspace=workspace,
            subscription=new_subscription,
            old_plan=old_subscription.plan if old_subscription else None,
            new_plan=plan,
            changed_by=request.user,
            reason="Bepul tarifga o'tish",
        )
        audit_log(
            workspace=workspace,
            actor=request.user,
            action="billing.free_plan",
            obj=plan,
            request=request,
        )
        messages.success(request, f"{plan.name} tarifi faollashtirildi.")
        return redirect("billing:overview")

    Subscription.objects.filter(
        workspace=workspace, status=Subscription.Status.PENDING
    ).update(status=Subscription.Status.CANCELED, canceled_at=now)
    subscription = Subscription.objects.create(
        workspace=workspace,
        plan=plan,
        status=Subscription.Status.PENDING,
        period=period,
        started_at=now,
    )
    txn_id = f"{workspace.pk}-{uuid.uuid4().hex[:16]}"
    payment = Payment.objects.create(
        workspace=workspace,
        subscription=subscription,
        provider=provider,
        provider_txn_id=txn_id,
        amount=amount,
        currency=plan.currency,
        status=Payment.Status.PENDING,
        payload={
            "period": period,
            "plan": plan.slug,
            "provider": provider,
            "initiated_by": request.user.pk,
        },
    )
    audit_log(
        workspace=workspace,
        actor=request.user,
        action="billing.payment_created",
        obj=subscription,
        message=txn_id,
        request=request,
    )
    notify(
        workspace=workspace,
        title="To'lov kutilmoqda",
        body=f"{plan.name} tarifi uchun to'lov yaratildi. Tranzaksiya: {txn_id}",
        kind="info",
    )
    if provider == "manual":
        messages.info(
            request,
            "To'lov yaratildi. Quyidagi kartaga o'tkazing — admin tekshirgach obuna faollashadi.",
        )
    else:
        messages.info(
            request,
            "To'lov yaratildi. Obuna faqat to'lov provayderidan server-server tasdiq kelgach faollashadi.",
        )
    target = checkout_url(payment)
    if target:
        return redirect(target)
    return redirect("billing:overview")


@csrf_exempt
@require_POST
def payment_webhook(request, provider):
    provider = (provider or "").lower()

    if provider == "click":
        try:
            data = request.POST.dict() if request.POST else json.loads(
                request.body.decode("utf-8")
            )
            if not isinstance(data, dict):
                raise ValueError("payload object bo'lishi kerak")
            return JsonResponse(handle_click(request, data))
        except ProviderConfigError as exc:
            return JsonResponse({"error": -1, "error_note": str(exc)}, status=503)
        except (ValueError, UnicodeDecodeError):
            return JsonResponse(
                {"error": -3, "error_note": "invalid json"}, status=400
            )

    if provider == "payme":
        try:
            payload = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse(_payme_error(None, *PAYME_ERRORS["parse"]))
        if not isinstance(payload, dict):
            return JsonResponse(_payme_error(None, *PAYME_ERRORS["request"]))
        try:
            return JsonResponse(handle_payme(request, payload))
        except ProviderConfigError as exc:
            return JsonResponse(
                _payme_error(payload.get("id"), *PAYME_ERRORS["auth"]), status=503
            )

    if provider != "manual":
        return JsonResponse({"ok": False, "error": "unknown provider"}, status=404)

    if not settings.PAYMENT_WEBHOOK_SECRET:
        return JsonResponse(
            {"ok": False, "error": "payment webhook secret sozlanmagan"},
            status=503,
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "invalid json"}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"ok": False, "error": "invalid payload"}, status=400)

    provided = request.headers.get("X-Zenvio-Signature", "")
    expected = hmac.new(
        str(settings.PAYMENT_WEBHOOK_SECRET).encode("utf-8"),
        request.body,
        hashlib.sha256,
    ).hexdigest()
    if not provided or not hmac.compare_digest(provided, expected):
        return JsonResponse({"ok": False, "error": "invalid signature"}, status=403)

    txn_id = str(payload.get("txn_id") or payload.get("transaction_id") or "")
    status = str(payload.get("status") or "").lower()
    if not txn_id:
        return JsonResponse({"ok": False, "error": "txn_id required"}, status=400)

    payment = Payment.objects.filter(
        provider=provider, provider_txn_id=txn_id
    ).first()
    if payment is None:
        return JsonResponse({"ok": False, "error": "payment not found"}, status=404)

    amount_raw = payload.get("amount")
    if amount_raw is not None:
        try:
            amount = Decimal(str(amount_raw))
        except (InvalidOperation, TypeError, ValueError):
            return JsonResponse({"ok": False, "error": "invalid amount"}, status=400)
        currency = str(payload.get("currency") or payment.currency).upper()
        if amount != payment.amount or currency != payment.currency.upper():
            return JsonResponse(
                {"ok": False, "error": "amount or currency mismatch"}, status=400
            )

    from apps.audit.models import WebhookEvent

    event, created = WebhookEvent.objects.get_or_create(
        provider=f"payment:{provider}",
        event_id=f"{txn_id}:{status}",
        defaults={"payload": payload, "status": WebhookEvent.Status.RECEIVED},
    )
    if not created:
        return JsonResponse({"ok": True, "duplicate": True})

    if status in ("success", "succeeded", "paid", "completed"):
        activate_paid_payment(payment)
        event.status = WebhookEvent.Status.PROCESSED
    elif status in ("failed", "canceled", "cancelled", "refunded"):
        was_paid = payment.status == Payment.Status.SUCCEEDED
        if not was_paid:
            payment.status = (
                Payment.Status.REFUNDED
                if status == "refunded"
                else Payment.Status.FAILED
            )
            payment.save(update_fields=["status"])
        elif status == "refunded":
            payment.status = Payment.Status.REFUNDED
            payment.save(update_fields=["status"])
            deactivate_paid_payment(
                payment, "To'lov qaytarildi, obuna bekor qilindi."
            )
        event.status = WebhookEvent.Status.PROCESSED
    else:
        event.status = WebhookEvent.Status.IGNORED
    event.processed_at = timezone.now()
    event.save(update_fields=["status", "processed_at"])
    return JsonResponse({"ok": True})
