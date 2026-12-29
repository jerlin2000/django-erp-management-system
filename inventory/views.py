import csv
from calendar import monthrange

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, F, IntegerField, Q, Sum, When, Window
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import localdate, localtime
from django.views.decorators.http import require_GET, require_http_methods

from .forms import LedgerDateForm, TransactionForm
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
        "reorder_count": Product.objects.with_available_stock().filter(
            available_stock__lte=F("reorder_point")
        ).count(),
        "total_products": Product.objects.count() if query or status else page.paginator.count,
    })


@staff_member_required
@require_GET
def replenishment(request):
    products = (
        Product.objects.with_available_stock()
        .filter(available_stock__lte=F("reorder_point"))
        .annotate(order_quantity=F("target_stock") - F("available_stock"))
        .order_by("available_stock", "sku")
    )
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
    return render(request, "inventory/replenishment.html", {"page": page})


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


def ledger_csv(product, entries, since, through, opening_stock):
    response = csv_download(f"stock-ledger-{product.pk}.csv")
    writer = csv.writer(response)
    writer.writerow(["SKU", "Date", "Type", "Transaction ID", "Quantity", "Stock balance"])
    sku = csv_text(product.sku)
    writer.writerow([sku, since, "Opening stock", "", "", opening_stock])
    balance = opening_stock
    movements = entries.order_by("created_at", "pk").values_list(
        "created_at", "kind", "pk", "quantity", "balance",
    )
    for recorded_at, kind, entry_id, quantity, balance in movements.iterator():
        writer.writerow([sku, localtime(recorded_at).isoformat(), csv_text(kind), entry_id, quantity, balance])
    writer.writerow([sku, through, "Closing stock", "", "", balance])
    return response


@staff_member_required
@permission_required("inventory.view_transaction", raise_exception=True)
@require_GET
def stock_ledger(request, product_id):
    product = get_object_or_404(Product.objects.with_available_stock(), pk=product_id)
    date_form = LedgerDateForm(request.GET)
    oldest_first = request.GET.get("order") == "oldest"
    today = localdate()
    context = {
        "product": product, "date_form": date_form,
        "today": today.isoformat(), "oldest_first": oldest_first,
        "month_start": today.replace(day=1).isoformat(),
        "month_end": today.replace(day=monthrange(today.year, today.month)[1]).isoformat(),
    }
    if not date_form.is_valid():
        return render(request, "inventory/stock_ledger.html", context)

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
    since = date_form.cleaned_data["since"]
    opening_stock = product.opening_stock
    if since:
        prior = product.transaction_set.filter(created_at__date__lt=since)
        prior_change = prior.aggregate(net=Sum(change, default=0))["net"]
        opening_stock += prior_change
        # Filtering the window removes older movements, so carry their net change forward.
        entries = entries.filter(created_at__date__gte=since).annotate(balance=F("balance") + prior_change)
    through = date_form.cleaned_data["through"]
    if through:
        entries = entries.filter(created_at__date__lte=through)

    if request.GET.get("format") == "csv":
        return ledger_csv(product, entries, since, through, opening_stock)

    if since or through:
        totals = entries.aggregate(
            purchased=Sum("quantity", filter=Q(kind="purchase"), default=0),
            sold=Sum("quantity", filter=Q(kind="sale"), default=0),
        )
    else:
        totals = {"purchased": product.purchased, "sold": product.sold}

    context.update(
        since=since, through=through, opening_stock=opening_stock, totals=totals,
        closing_stock=opening_stock + totals["purchased"] - totals["sold"],
    )
    if oldest_first:
        entries = entries.order_by("created_at", "pk")
    context["page"] = Paginator(entries, 25).get_page(request.GET.get("page"))
    return render(request, "inventory/stock_ledger.html", context)
