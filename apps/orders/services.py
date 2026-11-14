from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.services import notify

from .models import Order, OrderItem


def next_order_number(workspace):
    prefix = timezone.localdate().strftime("ORD-%Y%m%d-")
    count = Order.objects.filter(workspace=workspace, number__startswith=prefix).count() + 1
    number = f"{prefix}{count:04d}"
    while Order.objects.filter(workspace=workspace, number=number).exists():
        count += 1
        number = f"{prefix}{count:04d}"
    return number


@transaction.atomic
def create_ai_order_draft(conversation, text, product=None):
    """AI aniqlagan buyurtma niyati uchun tasdiqlash kutayotgan qoralama yaratadi."""
    recent = Order.objects.filter(
        conversation=conversation,
        status=Order.Status.NEW,
        created_at__gte=timezone.now() - timedelta(hours=1),
    ).exists()
    if recent:
        return None

    order = Order.objects.create(
        workspace=conversation.workspace,
        number=next_order_number(conversation.workspace),
        contact=conversation.contact,
        conversation=conversation,
        status=Order.Status.NEW,
        currency=product.currency if product is not None else "UZS",
        notes=f"AI qoralamasi: {(text or '')[:500]}",
    )
    if product is not None:
        OrderItem.objects.create(
            order=order,
            product=product,
            name=product.name,
            quantity=1,
            unit_price=product.price or 0,
        )
        order.recalculate()

    notify(
        workspace=conversation.workspace,
        title="Yangi buyurtma qoralamasi",
        body=f"AI suhbatdan #{order.number} buyurtma qoralamasini yaratdi. Tasdiqlang.",
        kind="info",
    )
    return order
