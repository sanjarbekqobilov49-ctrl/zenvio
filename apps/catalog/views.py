from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.permissions import role_required
from apps.core.services import audit_log
from apps.workspaces.models import WorkspaceMembership

from .forms import ProductForm
from .models import Product


@role_required()
def product_list(request):
    queryset = Product.objects.filter(workspace=request.workspace)
    search = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(sku__icontains=search)
            | Q(description__icontains=search)
        )
    if category:
        queryset = queryset.filter(category=category)
    categories = (
        Product.objects.filter(workspace=request.workspace)
        .exclude(category="")
        .values_list("category", flat=True)
        .distinct()
    )
    paginator = Paginator(queryset, 25)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "app/catalog_list.html",
        {
            "page_obj": page,
            "products": page.object_list,
            "categories": categories,
            "q": search,
            "category": category,
        },
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER)
def product_create(request):
    if request.method == "POST":
        form = ProductForm(request.POST)
        if form.is_valid():
            product = form.save(commit=False)
            product.workspace = request.workspace
            product.save()
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="product.create",
                obj=product,
                request=request,
            )
            messages.success(request, "Mahsulot qo'shildi.")
            return redirect("catalog:list")
    else:
        form = ProductForm()
    return render(request, "app/product_form.html", {"form": form, "is_new": True})


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER)
def product_edit(request, product_id):
    product = get_object_or_404(Product, pk=product_id, workspace=request.workspace)
    if request.method == "POST":
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            form.save()
            audit_log(
                workspace=request.workspace,
                actor=request.user,
                action="product.update",
                obj=product,
                request=request,
            )
            messages.success(request, "Mahsulot yangilandi.")
            return redirect("catalog:list")
    else:
        form = ProductForm(instance=product)
    return render(
        request, "app/product_form.html", {"form": form, "product": product, "is_new": False}
    )


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN, WorkspaceMembership.Role.MANAGER)
@require_POST
def product_toggle(request, product_id):
    product = get_object_or_404(Product, pk=product_id, workspace=request.workspace)
    product.is_available = not product.is_available
    product.save(update_fields=["is_available", "updated_at"])
    messages.success(request, "Mahsulot holati o'zgartirildi.")
    return redirect("catalog:list")


@role_required(WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.ADMIN)
@require_POST
def product_delete(request, product_id):
    product = get_object_or_404(Product, pk=product_id, workspace=request.workspace)
    audit_log(
        workspace=request.workspace,
        actor=request.user,
        action="product.delete",
        obj=product,
        request=request,
    )
    product.delete()
    messages.success(request, "Mahsulot o'chirildi.")
    return redirect("catalog:list")
