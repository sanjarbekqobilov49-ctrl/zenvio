from datetime import timedelta
from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import User
from apps.audit.models import AuditLog, BackgroundTaskRecord, WebhookEvent
from apps.billing.models import Payment, Plan, PlanChange, Subscription
from apps.billing.services import activate_paid_payment, deactivate_paid_payment
from apps.channels.models import ChannelConnection
from apps.core.services import audit_log, parse_uuid
from apps.orders.models import Order
from apps.usage.models import UsageRecord
from apps.workspaces.models import Workspace

from .forms import PlanForm


def staff_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied("Superadmin paneliga ruxsat yo'q.")
        return view_func(request, *args, **kwargs)

    return _wrapped


@staff_required
def dashboard(request):
    now = timezone.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    revenue = (
        Payment.objects.filter(status=Payment.Status.SUCCEEDED, paid_at__gte=month_start)
        .aggregate(total=Sum("amount"))["total"]
        or Decimal("0")
    )
    pending_revenue = (
        Payment.objects.filter(
            status=Payment.Status.PENDING, created_at__gte=month_start
        ).aggregate(total=Sum("amount"))["total"]
        or Decimal("0")
    )
    refunded_amount = (
        Payment.objects.filter(
            status=Payment.Status.REFUNDED, created_at__gte=month_start
        ).aggregate(total=Sum("amount"))["total"]
        or Decimal("0")
    )
    ai_cost = (
        UsageRecord.objects.filter(
            kind=UsageRecord.Kind.AI_COST, created_at__gte=month_start
        ).aggregate(total=Sum("quantity"))["total"]
        or Decimal("0")
    )
    context = {
        "users_count": User.objects.count(),
        "workspaces_count": Workspace.objects.count(),
        "active_subs": Subscription.objects.filter(
            status__in=Subscription.ACTIVE_STATUSES
        ).count(),
        "revenue": revenue,
        "pending_revenue": pending_revenue,
        "refunded_amount": refunded_amount,
        "ai_cost": ai_cost,
        "channels_connected": ChannelConnection.objects.filter(
            status=ChannelConnection.Status.CONNECTED
        ).count(),
        "webhook_errors": WebhookEvent.objects.filter(
            status=WebhookEvent.Status.FAILED
        ).count(),
        "pending_tasks": BackgroundTaskRecord.objects.filter(
            status__in=[BackgroundTaskRecord.Status.QUEUED, BackgroundTaskRecord.Status.RUNNING]
        ).count(),
        "recent_payments": Payment.objects.select_related("workspace").order_by("-created_at")[:8],
        "recent_events": AuditLog.objects.select_related("workspace", "actor").order_by("-created_at")[:10],
        "slow_channels": ChannelConnection.objects.filter(
            status=ChannelConnection.Status.ERROR
        ).select_related("workspace")[:8],
        "new_users_week": User.objects.filter(
            date_joined__gte=now - timedelta(days=7)
        ).count(),
    }
    return render(request, "studio/dashboard.html", context)


@staff_required
def users(request):
    queryset = User.objects.annotate(
        workspace_count=Count("memberships", distinct=True)
    ).order_by("-date_joined")
    search = request.GET.get("q", "").strip()
    if search:
        queryset = queryset.filter(
            Q(email__icontains=search) | Q(full_name__icontains=search)
        )
    page = Paginator(queryset, 30).get_page(request.GET.get("page"))
    return render(request, "studio/users.html", {"page_obj": page, "q": search})


@staff_required
@require_POST
def toggle_user(request, user_id):
    user = get_object_or_404(User, pk=user_id)
    if user == request.user:
        messages.error(request, "O'zingizni bloklay olmaysiz.")
        return redirect("platform_admin:users")
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    audit_log(
        actor=request.user,
        action="platform.toggle_user",
        obj=user,
        message="active" if user.is_active else "blocked",
        request=request,
    )
    messages.success(request, "Foydalanuvchi holati o'zgartirildi.")
    return redirect("platform_admin:users")


@staff_required
def workspaces(request):
    queryset = Workspace.objects.select_related("owner").annotate(
        member_count=Count("memberships", distinct=True),
        conversation_count=Count("conversations", distinct=True),
    ).order_by("-created_at")
    search = request.GET.get("q", "").strip()
    if search:
        queryset = queryset.filter(Q(name__icontains=search) | Q(owner__email__icontains=search))
    page = Paginator(queryset, 30).get_page(request.GET.get("page"))
    return render(request, "studio/workspaces.html", {"page_obj": page, "q": search})


@staff_required
@require_POST
def toggle_workspace(request, workspace_id):
    workspace = get_object_or_404(Workspace, pk=workspace_id)
    workspace.is_active = not workspace.is_active
    workspace.save(update_fields=["is_active"])
    audit_log(
        actor=request.user,
        workspace=workspace,
        action="platform.toggle_workspace",
        obj=workspace,
        message="active" if workspace.is_active else "disabled",
        request=request,
    )
    messages.success(request, "Ish maydoni holati o'zgartirildi.")
    return redirect("platform_admin:workspaces")


@staff_required
def plans(request):
    items = Plan.objects.order_by("sort_order", "price_monthly")
    return render(request, "studio/plans.html", {"plans": items})


@staff_required
def plan_create(request):
    if request.method == "POST":
        form = PlanForm(request.POST)
        if form.is_valid():
            plan = form.save()
            audit_log(
                actor=request.user, action="platform.plan_create", obj=plan, request=request
            )
            messages.success(request, "Tarif yaratildi.")
            return redirect("platform_admin:plans")
    else:
        form = PlanForm()
    return render(request, "studio/plan_form.html", {"form": form, "is_new": True})


@staff_required
def plan_edit(request, plan_id):
    plan = get_object_or_404(Plan, pk=plan_id)
    if request.method == "POST":
        form = PlanForm(request.POST, instance=plan)
        if form.is_valid():
            tracked = [
                "name",
                "price_monthly",
                "price_yearly",
                "max_channels",
                "max_staff",
                "max_contacts",
                "monthly_ai_replies",
                "max_ai_cost",
                "max_knowledge_docs",
                "trial_days",
                "is_active",
            ]
            before = {field: getattr(plan, field) for field in tracked}
            form.save()
            changes = [
                f"{field}: {before[field]} -> {getattr(plan, field)}"
                for field in tracked
                if before[field] != getattr(plan, field)
            ]
            audit_log(
                actor=request.user,
                action="platform.plan_update",
                obj=plan,
                message="; ".join(changes)[:500] or "changes=none",
                request=request,
            )
            messages.success(request, "Tarif yangilandi.")
            return redirect("platform_admin:plans")
    else:
        form = PlanForm(instance=plan)
    return render(
        request, "studio/plan_form.html", {"form": form, "plan": plan, "is_new": False}
    )


@staff_required
def payments(request):
    queryset = Payment.objects.select_related("workspace", "subscription__plan").order_by(
        "-created_at"
    )
    status = request.GET.get("status", "")
    if status:
        queryset = queryset.filter(status=status)
    page = Paginator(queryset, 30).get_page(request.GET.get("page"))
    return render(
        request,
        "studio/payments.html",
        {"page_obj": page, "status": status, "statuses": Payment.Status.choices},
    )


@staff_required
@require_POST
def payment_action(request, payment_id):
    payment = get_object_or_404(
        Payment.objects.select_related("subscription__plan"), pk=payment_id
    )
    action = request.POST.get("action")
    if action == "paid":
        payment, activated = activate_paid_payment(payment)
        message = "To'lov tasdiqlandi." if activated else "To'lov allaqachon tasdiqlangan."
    elif action in {"canceled", "refunded"}:
        if payment.status == Payment.Status.SUCCEEDED:
            deactivate_paid_payment(
                payment, reason="To'lov superadmin tomonidan qaytarildi."
            )
        payment.status = (
            Payment.Status.REFUNDED if action == "refunded" else Payment.Status.CANCELED
        )
        payment.save(update_fields=["status"])
        message = "To'lov holati yangilandi va obuna yopildi."
    else:
        messages.error(request, "Noma'lum amal.")
        return redirect("platform_admin:payments")
    audit_log(
        actor=request.user,
        workspace=payment.workspace,
        action=f"platform.payment_{action}",
        obj=payment,
        message=str(payment.status),
        request=request,
    )
    messages.success(request, message)
    return redirect("platform_admin:payments")


@staff_required
def subscriptions(request):
    queryset = Subscription.objects.select_related("workspace", "plan").order_by(
        "-created_at"
    )
    status = request.GET.get("status", "")
    if status:
        queryset = queryset.filter(status=status)
    page = Paginator(queryset, 30).get_page(request.GET.get("page"))
    return render(
        request,
        "studio/subscriptions.html",
        {
            "page_obj": page,
            "status": status,
            "statuses": Subscription.Status.choices,
            "plans": Plan.objects.filter(is_active=True).order_by(
                "sort_order", "price_monthly"
            ),
            "plan_changes": PlanChange.objects.select_related(
                "workspace", "old_plan", "new_plan", "changed_by"
            ).order_by("-created_at")[:20],
        },
    )


@staff_required
@require_POST
def subscription_extend(request, subscription_id):
    subscription = get_object_or_404(
        Subscription.objects.select_related("workspace", "plan"), pk=subscription_id
    )
    try:
        days = int(request.POST.get("days", "30"))
    except ValueError:
        days = 0
    if days < 1 or days > 366:
        messages.error(request, "Muddat 1 va 366 kun orasida bo'lishi kerak.")
        return redirect("platform_admin:subscriptions")
    now = timezone.now()
    base = subscription.current_period_end
    if base is None or base < now:
        base = now
    subscription.current_period_end = base + timedelta(days=days)
    subscription.status = Subscription.Status.ACTIVE
    subscription.canceled_at = None
    subscription.save(
        update_fields=["current_period_end", "status", "canceled_at", "updated_at"]
    )
    audit_log(
        actor=request.user,
        workspace=subscription.workspace,
        action="platform.subscription_extend",
        obj=subscription,
        message=f"+{days} days",
        request=request,
    )
    messages.success(request, f"Obuna {days} kunga uzaytirildi.")
    return redirect("platform_admin:subscriptions")


@staff_required
@require_POST
def subscription_change_plan(request, subscription_id):
    subscription = get_object_or_404(
        Subscription.objects.select_related("workspace", "plan"), pk=subscription_id
    )
    plan_id = parse_uuid(request.POST.get("plan_id"))
    if plan_id is None:
        messages.error(request, "Tarifni tanlang.")
        return redirect("platform_admin:subscriptions")
    plan = get_object_or_404(Plan, pk=plan_id)
    if plan.pk == subscription.plan_id:
        messages.info(request, "Obuna allaqachon shu tarifda.")
        return redirect("platform_admin:subscriptions")
    old_plan = subscription.plan
    subscription.plan = plan
    subscription.save(update_fields=["plan", "updated_at"])
    PlanChange.objects.create(
        workspace=subscription.workspace,
        subscription=subscription,
        old_plan=old_plan,
        new_plan=plan,
        changed_by=request.user,
        reason=(request.POST.get("reason") or "Superadmin o'zgartirdi")[:255],
    )
    audit_log(
        actor=request.user,
        workspace=subscription.workspace,
        action="platform.subscription_change_plan",
        obj=subscription,
        message=f"{old_plan.name} -> {plan.name}",
        request=request,
    )
    messages.success(request, f"Tarif {plan.name} ga o'zgartirildi.")
    return redirect("platform_admin:subscriptions")


@staff_required
def integrations(request):
    channels = ChannelConnection.objects.select_related("workspace").order_by("-created_at")
    events = WebhookEvent.objects.order_by("-created_at")[:50]
    tasks = BackgroundTaskRecord.objects.order_by("-created_at")[:50]
    return render(
        request,
        "studio/integrations.html",
        {"channels": channels, "events": events, "tasks": tasks},
    )


@staff_required
def audit(request):
    queryset = AuditLog.objects.select_related("workspace", "actor").order_by("-created_at")
    search = request.GET.get("q", "").strip()
    if search:
        queryset = queryset.filter(
            Q(action__icontains=search) | Q(message__icontains=search)
        )
    page = Paginator(queryset, 50).get_page(request.GET.get("page"))
    return render(request, "studio/audit.html", {"page_obj": page, "q": search})


@staff_required
def orders(request):
    queryset = Order.objects.select_related("workspace", "contact").order_by("-created_at")
    page = Paginator(queryset, 30).get_page(request.GET.get("page"))
    return render(request, "studio/orders.html", {"page_obj": page})
