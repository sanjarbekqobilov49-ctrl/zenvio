from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.catalog.models import Product
from apps.core.permissions import role_required
from apps.core.services import audit_log, parse_uuid
from apps.workspaces.models import WorkspaceMembership

from .forms import OrderForm, OrderItemFormSet
from .models import Order, OrderItem
from .services import next_order_number


MAX_AMOUNT = Decimal("1000000000000")  # 10^12, max_digits=14 / decimal_places=2
MAX_QUANTITY = 1_000_000


def _parse_item_values(request):
    name = (request.POST.get("name") or "").strip()
    try:
        quantity = int(request.POST.get("quantity") or "1")
        unit_price = Decimal(request.POST.get("unit_price") or "0")
    except (ValueError, InvalidOperation):
        return None, None, None, "Miqdor yoki narx noto'g'ri."
    if quantity < 1:
        return None, None, None, "Miqdor 1 yoki undan katta bo'lishi kerak."
    if not unit_price.is_finite() or unit_price < 0:
        return None, None, None, "Narx manfiy yoki noto'g'ri bo'lishi mumkin emas."
    # DecimalField(max_digits=14, decimal_places=2) chegarasi; aks holda
    # PostgreSQL'da DataError (500) yuz beradi.
    if unit_price >= MAX_AMOUNT or quantity > MAX_QUANTITY or unit_price * quantity >= MAX_AMOUNT:
        return None, None, None, "Miqdor yoki narx juda katta."
    unit_price = unit_price.quantize(Decimal("0.01"))
    if not name:
        return None, None, None, "Mahsulot nomini kiriting."
    return name, quantity, unit_price, ""


def _next_number(workspace):
    return next_order_number(workspace)


@role_required()
def order_list(request):
    queryset = Order.objects.filter(workspace=request.workspace).select_related(
        "contact", "assigned_to"
    )
    status = request.GET.get("status", "")
    payment = request.GET.get("payment", "")
    search = request.GET.get("q", "").strip()
    if status:
        queryset = queryset.filter(status=status)
    if payment:
        queryset = queryset.filter(payment_status=payment)
    if search:
        queryset = queryset.filter(number__icontains=search)
    paginator = Paginator(queryset, 25)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "app/orders_list.html",
        {
            "page_obj": page,
            "orders": page.object_list,
            "statuses": Order.Status.choices,
            "payment_statuses": Order.PaymentStatus.choices,
            "q": search,
            "status": status,
            "payment": payment,
        },
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER, WorkspaceMembership.Role.OPERATOR)
def order_create(request):
    from apps.inbox.models import Conversation

    conversation_id = request.POST.get("conversation") or request.GET.get("conversation")
    conversation = None
    if conversation_id:
        conversation_uuid = parse_uuid(conversation_id)
        if conversation_uuid is not None:
            conversation = Conversation.objects.filter(
                pk=conversation_uuid, workspace=request.workspace
            ).first()
        conversation_id = str(conversation.pk) if conversation else ""
    initial = {}
    if conversation and conversation.contact_id:
        initial["contact"] = conversation.contact

    if request.method == "POST":
        form = OrderForm(request.POST, workspace=request.workspace, initial=initial)
        formset = OrderItemFormSet(
            request.POST, form_kwargs={"workspace": request.workspace}
        )
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                order = form.save(commit=False)
                order.workspace = request.workspace
                order.number = _next_number(request.workspace)
                order.conversation = conversation
                order.save()
                for item_form in formset.forms:
                    if not item_form.cleaned_data or item_form.cleaned_data.get("DELETE"):
                        continue
                    item = item_form.save(commit=False)
                    item.order = order
                    item.save()
                order.recalculate()
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="order.create",
                obj=order,
                request=request,
            )
            messages.success(request, f"Buyurtma {order.number} yaratildi.")
            return redirect("orders:detail", order_id=order.pk)
    else:
        form = OrderForm(workspace=request.workspace, initial=initial)
        formset = OrderItemFormSet(
            instance=Order(), form_kwargs={"workspace": request.workspace}
        )
    return render(
        request,
        "app/order_form.html",
        {"form": form, "formset": formset, "conversation_id": conversation_id},
    )


@role_required()
def order_detail(request, order_id):
    order = get_object_or_404(
        Order.objects.select_related("contact", "conversation"), pk=order_id, workspace=request.workspace
    )
    return render(
        request,
        "app/order_detail.html",
        {
            "order": order,
            "items": order.items.select_related("product"),
            "statuses": Order.Status.choices,
            "payment_statuses": Order.PaymentStatus.choices,
            "can_manage": request.membership.role
            in (
                WorkspaceMembership.Role.OWNER,
                WorkspaceMembership.Role.ADMIN,
                WorkspaceMembership.Role.MANAGER,
            ),
        },
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER, WorkspaceMembership.Role.OPERATOR)
@require_POST
def order_change_status(request, order_id):
    order = get_object_or_404(Order, pk=order_id, workspace=request.workspace)
    status = request.POST.get("status")
    if status not in Order.Status.values:
        messages.error(request, "Noto'g'ri holat.")
        return redirect("orders:detail", order_id=order.pk)
    order.status = status
    order.save(update_fields=["status", "updated_at"])
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="order.change_status",
        obj=order,
        message=status,
        request=request,
    )
    messages.success(request, "Buyurtma holati yangilandi.")
    return redirect("orders:detail", order_id=order.pk)


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def order_mark_paid(request, order_id):
    order = get_object_or_404(Order, pk=order_id, workspace=request.workspace)
    order.payment_status = Order.PaymentStatus.PAID
    order.save(update_fields=["payment_status", "updated_at"])
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="order.mark_paid",
        obj=order,
        message="Vakolatli xodim tomonidan tasdiqlandi.",
        request=request,
    )
    messages.success(request, "To'lov holati tasdiqlandi.")
    return redirect("orders:detail", order_id=order.pk)


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER, WorkspaceMembership.Role.OPERATOR)
@require_POST
def order_add_item(request, order_id):
    order = get_object_or_404(Order, pk=order_id, workspace=request.workspace)
    product_id = parse_uuid(request.POST.get("product"))
    product = None
    if product_id:
        product = Product.objects.filter(
            pk=product_id, workspace=request.workspace
        ).first()
    name = (request.POST.get("name") or "").strip()
    if not name and product is not None:
        name = product.name
        request.POST = request.POST.copy()
        request.POST["name"] = name
    name, quantity, unit_price, error = _parse_item_values(request)
    if error:
        messages.error(request, error)
        return redirect("orders:detail", order_id=order.pk)
    OrderItem.objects.create(
        order=order,
        product=product,
        name=name,
        quantity=quantity,
        unit_price=unit_price,
    )
    order.recalculate()
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="order.add_item",
        obj=order,
        message=name,
        request=request,
    )
    messages.success(request, "Mahsulot buyurtmaga qo'shildi.")
    return redirect("orders:detail", order_id=order.pk)


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER, WorkspaceMembership.Role.OPERATOR)
@require_POST
def order_edit_item(request, order_id, item_id):
    order = get_object_or_404(Order, pk=order_id, workspace=request.workspace)
    item = get_object_or_404(OrderItem, pk=item_id, order=order)
    name, quantity, unit_price, error = _parse_item_values(request)
    if error:
        messages.error(request, error)
        return redirect("orders:detail", order_id=order.pk)
    item.name = name
    item.quantity = quantity
    item.unit_price = unit_price
    item.save(update_fields=["name", "quantity", "unit_price"])
    order.recalculate()
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="order.edit_item",
        obj=order,
        message=name,
        request=request,
    )
    messages.success(request, "Buyurtma qatori yangilandi.")
    return redirect("orders:detail", order_id=order.pk)


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER, WorkspaceMembership.Role.OPERATOR)
@require_POST
def order_delete_item(request, order_id, item_id):
    order = get_object_or_404(Order, pk=order_id, workspace=request.workspace)
    item = get_object_or_404(OrderItem, pk=item_id, order=order)
    name = item.name
    item.delete()
    order.recalculate()
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="order.delete_item",
        obj=order,
        message=name,
        request=request,
    )
    messages.success(request, "Buyurtma qatori o'chirildi.")
    return redirect("orders:detail", order_id=order.pk)
