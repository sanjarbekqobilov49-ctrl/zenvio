from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.services import notify, notify_once
from apps.usage.models import UsageRecord

from .models import Payment, PlanChange, Subscription

PERIOD_DAYS = {
    Subscription.Period.MONTHLY: 30,
    Subscription.Period.YEARLY: 365,
}


def period_days(period):
    return PERIOD_DAYS.get(period, PERIOD_DAYS[Subscription.Period.MONTHLY])


def payment_period(payment):
    payload_period = (payment.payload or {}).get("period")
    if payload_period == Subscription.Period.YEARLY:
        return Subscription.Period.YEARLY
    if payload_period == Subscription.Period.MONTHLY:
        return Subscription.Period.MONTHLY
    if payment.subscription and payment.subscription.period == Subscription.Period.YEARLY:
        return Subscription.Period.YEARLY
    return Subscription.Period.MONTHLY



def active_subscription(workspace):
    return workspace.active_subscription


def plan_for(workspace):
    subscription = active_subscription(workspace)
    if subscription is None or not subscription.is_active:
        return None
    return subscription.plan


def _usage_sum(workspace, kind, start):
    from django.db.models import Sum

    value = (
        UsageRecord.objects.filter(workspace=workspace, kind=kind, created_at__gte=start)
        .aggregate(total=Sum("quantity"))["total"]
    )
    return value or Decimal("0")


def local_month_start(workspace):
    try:
        tz = ZoneInfo(workspace.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo(settings.TIME_ZONE)
    local_now = timezone.now().astimezone(tz)
    start_local = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start_local.astimezone(ZoneInfo("UTC"))


def quota_period_start(workspace):
    subscription = active_subscription(workspace)
    if subscription is not None and subscription.current_period_end is not None:
        step = timedelta(days=period_days(subscription.period))
        start = subscription.current_period_end - step
        # Obuna muddatidan oldin uzaytirilsa current_period_end bir necha davr
        # oldinga suriladi. Shunda boshlanish sanasi kelajakda qolib, ishlatilgan
        # AI javoblari 0 deb hisoblanmasligi uchun joriy davrga qaytaramiz.
        now = timezone.now()
        while start > now:
            start -= step
        return start
    return local_month_start(workspace)


def ai_quota(workspace):
    subscription = active_subscription(workspace)
    if subscription is None:
        return {"limit": 0, "used": 0, "remaining": 0, "cost_used": Decimal("0"), "cost_limit": Decimal("0")}
    plan = subscription.plan
    start = quota_period_start(workspace)
    used = _usage_sum(workspace, UsageRecord.Kind.AI_REPLY, start)
    limit = plan.monthly_ai_replies
    remaining = max(Decimal("0"), Decimal(limit) - used)
    cost_used = _usage_sum(workspace, UsageRecord.Kind.AI_COST, start)
    return {
        "limit": limit,
        "used": int(used),
        "remaining": int(remaining),
        "cost_used": cost_used,
        "cost_limit": plan.max_ai_cost,
    }


def can_use_ai(workspace, estimated_cost=Decimal("0")):
    subscription = active_subscription(workspace)
    if subscription is None or not subscription.is_active:
        return False, "Obuna faol emas."
    quota = ai_quota(workspace)
    if quota["limit"] and quota["used"] >= quota["limit"]:
        return False, "AI javoblari limiti tugagan."
    if (
        quota["cost_limit"]
        and Decimal(quota["cost_used"]) + Decimal(estimated_cost)
        > Decimal(quota["cost_limit"])
    ):
        return False, "AI xarajat limiti tugagan."
    return True, ""


def enforce_channel_limit(workspace):
    plan = plan_for(workspace)
    if plan is None:
        return False, "Faol obuna yo'q. Avval tarifni tanlang."
    count = workspace.channels.count()
    if count >= plan.max_channels:
        return False, f"{plan.name} tarifida {plan.max_channels} ta kanal ruxsat etilgan."
    return True, ""


def enforce_staff_limit(workspace):
    plan = plan_for(workspace)
    if plan is None:
        return False, "Faol obuna yo'q. Avval tarifni tanlang."
    count = workspace.memberships.filter(is_active=True).count()
    if count >= plan.max_staff:
        return False, f"{plan.name} tarifida {plan.max_staff} ta xodim ruxsat etilgan."
    return True, ""


def enforce_contact_limit(workspace):
    plan = plan_for(workspace)
    if plan is None:
        return False, "Faol obuna yo'q. Avval tarifni tanlang."
    count = workspace.contacts.count()
    if count >= plan.max_contacts:
        return False, f"{plan.name} tarifida {plan.max_contacts} ta kontakt ruxsat etilgan."
    return True, ""


def warn_if_near_ai_limit(workspace):
    quota = ai_quota(workspace)
    if not quota["limit"]:
        return
    if quota["used"] >= int(quota["limit"] * 0.8) and quota["used"] < quota["limit"]:
        notify_once(
            workspace=workspace,
            title="AI limiti yaqinlashmoqda",
            body=f"{quota['used']}/{quota['limit']} AI javobi ishlatildi.",
            kind="warning",
            cooldown_hours=24,
        )


@transaction.atomic
def activate_paid_payment(payment):
    """To'lov webhook'i orqali obunani idempotent faollashtiradi."""
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.amount is None or payment.amount <= 0:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status"])
        return payment, False
    if payment.status == Payment.Status.SUCCEEDED:
        return payment, False

    payment.status = Payment.Status.SUCCEEDED
    payment.paid_at = timezone.now()
    payment.save(update_fields=["status", "paid_at"])

    subscription = payment.subscription
    if subscription is None:
        return payment, True

    old_subscription = (
        Subscription.objects.filter(
            workspace=payment.workspace, status__in=Subscription.ACTIVE_STATUSES
        )
        .exclude(pk=subscription.pk)
        .select_related("plan")
        .first()
    )

    now = timezone.now()
    Subscription.objects.filter(
        workspace=payment.workspace, status__in=Subscription.ACTIVE_STATUSES
    ).exclude(pk=subscription.pk).update(
        status=Subscription.Status.CANCELED, canceled_at=now
    )
    period = payment_period(payment)
    base = subscription.current_period_end
    if base is None or base < now:
        base = now
    subscription.status = Subscription.Status.ACTIVE
    subscription.period = period
    subscription.started_at = subscription.started_at or now
    subscription.current_period_end = base + timedelta(days=period_days(period))
    subscription.save(
        update_fields=[
            "status",
            "period",
            "started_at",
            "current_period_end",
            "updated_at",
        ]
    )
    old_plan = old_subscription.plan if old_subscription else None
    if old_plan is None or old_plan.pk != subscription.plan_id:
        PlanChange.objects.create(
            workspace=payment.workspace,
            subscription=subscription,
            old_plan=old_plan,
            new_plan=subscription.plan,
            reason=f"To'lov tasdiqlandi: {payment.provider_txn_id}",
        )
    notify(
        workspace=payment.workspace,
        title="Obuna faollashtirildi",
        body=f"{subscription.plan.name} tarifi to'lov tasdiqlangach faollashtirildi.",
        kind="success",
    )
    return payment, True


@transaction.atomic
def deactivate_paid_payment(payment, reason=""):
    """Qaytarilgan yoki bekor qilingan to'lov obunasini yopadi."""
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    subscription = payment.subscription
    if subscription is None:
        return payment, False
    subscription = Subscription.objects.select_for_update().get(pk=subscription.pk)
    if subscription.status not in Subscription.ACTIVE_STATUSES:
        return payment, False
    now = timezone.now()
    subscription.status = Subscription.Status.CANCELED
    subscription.canceled_at = now
    if subscription.current_period_end is None or subscription.current_period_end > now:
        subscription.current_period_end = now
    subscription.save(
        update_fields=["status", "canceled_at", "current_period_end", "updated_at"]
    )
    notify(
        workspace=payment.workspace,
        title="Obuna bekor qilindi",
        body=reason or f"{subscription.plan.name} tarifi to'lov qaytarilishi sabab yopildi.",
        kind="warning",
    )
    return payment, True
