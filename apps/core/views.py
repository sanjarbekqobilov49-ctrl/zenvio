from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.core.forms import ContactRequestForm
from apps.core.permissions import role_required
from apps.core.services import client_ip


def home(request):
    from apps.billing.models import Plan

    plans = Plan.objects.filter(is_active=True).order_by("sort_order", "price_monthly")
    return render(request, "public/home.html", {"plans": plans})


def features(request):
    return render(request, "public/features.html")


def pricing(request):
    from apps.billing.models import Plan

    plans = Plan.objects.filter(is_active=True).order_by("sort_order", "price_monthly")
    return render(request, "public/pricing.html", {"plans": plans})


def faq(request):
    return render(request, "public/faq.html")


def privacy(request):
    return render(request, "public/privacy.html")


def terms(request):
    return render(request, "public/terms.html")


def contact(request):
    if request.method == "POST":
        key = f"contact-request:{client_ip(request)}"
        if cache.get(key):
            messages.warning(request, "So'rov yuborilgan. Iltimos, birozdan so'ng qayta urinib ko'ring.")
            return redirect("public:contact")
        form = ContactRequestForm(request.POST)
        if form.is_valid():
            item = form.save(commit=False)
            item.ip_address = client_ip(request)
            item.save()
            cache.set(key, True, 60)
            messages.success(request, "So'rovingiz qabul qilindi. Tez orada bog'lanamiz.")
            return redirect("public:contact")
    else:
        form = ContactRequestForm()
    return render(request, "public/contact.html", {"form": form})


def robots_txt(request):
    sitemap_url = request.build_absolute_uri("/sitemap.xml")
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /app/",
        "Disallow: /studio/",
        "Disallow: /accounts/",
        f"Sitemap: {sitemap_url}",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")


def sitemap_xml(request):
    names = ["home", "features", "pricing", "faq", "contact", "privacy", "terms"]
    urls = []
    for name in names:
        location = request.build_absolute_uri(reverse(f"public:{name}"))
        urls.append(f"<url><loc>{location}</loc><changefreq>weekly</changefreq></url>")
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(urls)
        + "</urlset>"
    )
    return HttpResponse(xml, content_type="application/xml")


def error_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def error_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def error_500(request):
    return render(request, "errors/500.html", status=500)


@login_required
@role_required()
def dashboard(request):
    from apps.audit.models import AuditLog
    from apps.billing.services import quota_period_start
    from apps.channels.models import ChannelConnection
    from apps.contacts.models import Contact
    from apps.inbox.models import Conversation, Message
    from apps.orders.models import Order
    from apps.usage.models import UsageRecord

    workspace = request.workspace
    now = timezone.now()
    # "Bugun" foydalanuvchining mahalliy vaqti (TIME_ZONE) bo'yicha hisoblanadi;
    # UTC yarim tunidan emas (Toshkentda 05:00 gacha kecha hisoblanardi).
    today = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = quota_period_start(workspace)

    conversations = Conversation.objects.filter(workspace=workspace)
    stats = {
        "new_today": conversations.filter(created_at__gte=today).count(),
        "contacts": Contact.objects.filter(workspace=workspace).count(),
        "pending": conversations.filter(status=Conversation.Status.PENDING).count(),
        "ai_answered": conversations.filter(Q(ai_replied=True)).count(),
        "handed_off": conversations.filter(assigned_to__isnull=False).count(),
        "orders": Order.objects.filter(workspace=workspace).count(),
        "open_conversations": conversations.filter(status=Conversation.Status.OPEN).count(),
    }

    usage_qs = UsageRecord.objects.filter(
        workspace=workspace, kind=UsageRecord.Kind.AI_REPLY, created_at__gte=month_start
    )
    ai_used = usage_qs.aggregate(total=Sum("quantity"))["total"] or 0
    ai_cost = usage_qs.aggregate(total=Sum("cost"))["total"] or Decimal("0")

    subscription = getattr(workspace, "active_subscription", None)
    plan = subscription.plan if subscription else None
    limit = plan.monthly_ai_replies if plan else 0
    usage_percent = int(min(100, (ai_used / limit) * 100)) if limit else 0

    channels = ChannelConnection.objects.filter(workspace=workspace)
    recent_conversations = conversations.select_related("contact", "channel").order_by(
        "-last_message_at", "-created_at"
    )[:6]
    recent_activity = (
        AuditLog.objects.filter(workspace=workspace).select_related("actor").order_by("-created_at")[:8]
    )
    recent_orders = Order.objects.filter(workspace=workspace).order_by("-created_at")[:5]

    context = {
        "stats": stats,
        "ai_used": ai_used,
        "ai_cost": ai_cost,
        "ai_limit": limit,
        "usage_percent": usage_percent,
        "plan": plan,
        "subscription": subscription,
        "channels": channels,
        "recent_conversations": recent_conversations,
        "recent_activity": recent_activity,
        "recent_orders": recent_orders,
        "today": today,
    }
    return render(request, "app/dashboard.html", context)


@login_required
@role_required()
def reports(request):
    from apps.channels.models import ChannelConnection
    from apps.inbox.models import Conversation, Message
    from apps.orders.models import Order
    from apps.usage.models import UsageRecord

    workspace = request.workspace
    conversations = Conversation.objects.filter(workspace=workspace)
    by_status = conversations.values("status").annotate(total=Count("id"))
    by_channel = conversations.values("channel__name", "channel__kind").annotate(total=Count("id"))
    ai_messages = Message.objects.filter(
        conversation__workspace=workspace, author_type=Message.AuthorType.AI
    ).count()
    operator_messages = Message.objects.filter(
        conversation__workspace=workspace, author_type=Message.AuthorType.OPERATOR
    ).count()
    usage = (
        UsageRecord.objects.filter(workspace=workspace)
        .values("kind")
        .annotate(total=Sum("quantity"), cost=Sum("cost"))
        .order_by("kind")
    )
    orders = Order.objects.filter(workspace=workspace)
    order_stats = {
        "total": orders.count(),
        "revenue": orders.exclude(status=Order.Status.CANCELED).aggregate(
            total=Sum("total")
        )["total"]
        or 0,
    }
    context = {
        "by_status": by_status,
        "by_channel": by_channel,
        "ai_messages": ai_messages,
        "operator_messages": operator_messages,
        "usage": usage,
        "order_stats": order_stats,
    }
    return render(request, "app/reports.html", context)


@login_required
@require_POST
def switch_workspace(request, workspace_id):
    from apps.workspaces.models import WorkspaceMembership

    membership = get_object_or_404(
        WorkspaceMembership,
        workspace_id=workspace_id,
        user=request.user,
        is_active=True,
        workspace__is_active=True,
    )
    request.session["workspace_id"] = str(membership.workspace_id)
    messages.success(request, f"{membership.workspace.name} ish maydoniga o'tildi.")
    next_url = request.POST.get("next") or ""
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = ""
    return redirect(next_url or "app:dashboard")
