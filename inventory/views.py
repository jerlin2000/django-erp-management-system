import csv

from django import urls
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, F, IntegerField, Q, Sum, When, Window
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .forms import TransactionForm
from .models import Product, Transaction

STOCK_FILTERS = {
    "in-stock": {"available_stock__gt": F("reorder_point")},
    "low-stock": {"available_stock__gt": 0, "available_stock__lte": F("reorder_point")},
    "out-of-stock": {"available_stock__lte": 0},
}


def inventory_selection(params):
    query = params.get("q", "").strip()
    status = params.get("status", "")
    if status not in STOCK_FILTERS:
        status = ""

    products = Product.objects.matching_product(query).with_available_stock().order_by("sku")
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
        "reorder_count": Product.objects.with_available_stock().filter(
            available_stock__lte=F("reorder_point")
        ).count(),
        "total_products": Product.objects.count() if query or status else page.paginator.count,
    })


@staff_member_required
@require_GET
def replenishment(request):
    query = request.GET.get("q", "").strip()
    target_needed = request.GET.get("target_needed") == "1"
    products = (
        Product.objects.matching_product(query).with_available_stock()
        .filter(available_stock__lte=F("reorder_point"))
        .annotate(order_quantity=F("target_stock") - F("available_stock"))
        .order_by("available_stock", "sku")
    )
    if target_needed:
        products = products.filter(target_stock__isnull=True)
    if request.GET.get("format") == "csv":
        response = csv_download("replenishment.csv")
        writer = csv.writer(response)
        writer.writerow(["SKU", "Product", "Available stock", "Reorder point", "Target stock", "Suggested quantity"])
        for product in products.iterator():
            writer.writerow([
                csv_text(product.sku), csv_text(product.name), product.available_stock,
                product.reorder_point, product.target_stock, product.order_quantity,
            ])
        return response
    page = Paginator(products, 25).get_page(request.GET.get("page"))
    return render(request, "inventory/replenishment.html", {
        "page": page, "query": query, "target_needed": target_needed,
    })


def csv_download(filename):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    return response


def csv_text(value):
    if value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


@staff_member_required
@require_GET
def export_inventory(request):
    products, _, _ = inventory_selection(request.GET)
    response = csv_download("inventory.csv")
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
def movements(request, product_id=None):
    can_add = request.user.has_perm("inventory.add_transaction")
    if not can_add and (product_id is not None or request.method == "POST"):
        raise PermissionDenied

    data = request.POST if request.method == "POST" else None
    product = None
    form = None
    if product_id is not None:
        product = get_object_or_404(Product.objects.with_available_stock(), pk=product_id)
        form = TransactionForm.for_receipt(product, data)
    elif can_add:
        form = TransactionForm(data)

    if request.method == "POST":
        with transaction.atomic():
            if form.is_valid():
                form.save()
                if product is not None and request.POST.get("return_to") == "replenishment":
                    filters = {key: request.GET[key] for key in ("q", "target_needed", "page") if key in request.GET}
                    return redirect(urls.reverse("replenishment", query=filters))
                return redirect("movements")

    if product is not None:
        last_purchase = product.transaction_set.filter(kind="purchase").order_by("-created_at", "-pk").first()
        return render(request, "inventory/receive_stock.html", {
            "product": product, "form": form, "last_purchase": last_purchase,
        })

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


@staff_member_required
@permission_required("inventory.view_transaction", raise_exception=True)
@require_GET
def stock_ledger(request, product_id):
    product = get_object_or_404(Product.objects.with_available_stock(), pk=product_id)
    change = Case(
        When(kind="purchase", then=F("quantity")),
        When(kind="sale", then=-F("quantity")),
        default=0,
        output_field=IntegerField(),
    )
    entries = product.transaction_set.annotate(
        balance=F("product__opening_stock") + Window(
            expression=Sum(change), order_by=["created_at", "pk"],
        ),
    ).order_by("-created_at", "-pk")
    page = Paginator(entries, 25).get_page(request.GET.get("page"))
    return render(request, "inventory/stock_ledger.html", {"product": product, "page": page})
