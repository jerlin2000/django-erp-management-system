import csv

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .forms import TransactionForm
from .models import Product, Transaction

LOW_STOCK_LIMIT = 10
STOCK_FILTERS = {
    "in-stock": {"available_stock__gt": LOW_STOCK_LIMIT},
    "low-stock": {"available_stock__gt": 0, "available_stock__lte": LOW_STOCK_LIMIT},
    "out-of-stock": {"available_stock__lte": 0},
}


def inventory_selection(params):
    query = params.get("q", "").strip()
    status = params.get("status", "")
    if status not in STOCK_FILTERS:
        status = ""

    products = Product.objects.with_available_stock().order_by("sku")
    if query:
        products = products.filter(Q(sku__icontains=query) | Q(name__icontains=query))
    if status:
        products = products.filter(**STOCK_FILTERS[status])
    return products, query, status


@staff_member_required
@require_GET
def dashboard(request):
    products, query, status = inventory_selection(request.GET)
    page = Paginator(products, 25).get_page(request.GET.get("page"))
    rows = [(product, product.available_stock) for product in page.object_list]
    return render(request, "inventory/dashboard.html", {
        "page": page,
        "rows": rows,
        "query": query,
        "stock_status": status,
        "low_stock_limit": LOW_STOCK_LIMIT,
        "total_products": Product.objects.count() if query or status else page.paginator.count,
    })


def csv_text(value):
    if value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


@staff_member_required
@require_GET
def export_inventory(request):
    products, _, _ = inventory_selection(request.GET)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="inventory.csv"'
    response["Cache-Control"] = "private, no-store"
    writer = csv.writer(response)
    writer.writerow(["SKU", "Product", "Opening stock", "Purchased", "Sold", "Available stock"])
    for product in products.iterator():
        writer.writerow([
            csv_text(product.sku), csv_text(product.name), product.opening_stock,
            product.purchased, product.sold, product.available_stock,
        ])
    return response


@staff_member_required
@permission_required("inventory.view_transaction", raise_exception=True)
@require_http_methods(["GET", "POST"])
def movements(request):
    form = None
    can_add = request.user.has_perm("inventory.add_transaction")
    if request.method == "POST":
        if not can_add:
            raise PermissionDenied
        form = TransactionForm(request.POST)
        with transaction.atomic():
            if form.is_valid():
                form.save()
                return redirect("movements")
    elif can_add:
        form = TransactionForm()

    query = request.GET.get("q", "").strip()
    kind = request.GET.get("kind", "")
    history = Transaction.objects.select_related("product").order_by("-created_at", "-pk")
    if query:
        history = history.filter(Q(product__sku__icontains=query) | Q(product__name__icontains=query))
    if kind in {"purchase", "sale"}:
        history = history.filter(kind=kind)
    page = Paginator(history, 25).get_page(request.GET.get("page"))
    return render(request, "inventory/movements.html", {
        "form": form, "page": page, "query": query, "kind": kind,
    })
