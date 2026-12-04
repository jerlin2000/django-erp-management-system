from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Q
from django.shortcuts import render

from .models import Product

LOW_STOCK_LIMIT = 10
STOCK_FILTERS = {
    "in-stock": {"available_stock__gt": LOW_STOCK_LIMIT},
    "low-stock": {"available_stock__gt": 0, "available_stock__lte": LOW_STOCK_LIMIT},
    "out-of-stock": {"available_stock__lte": 0},
}


@staff_member_required
def dashboard(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if status not in STOCK_FILTERS:
        status = ""

    products = Product.objects.with_available_stock().order_by("sku")
    if query:
        products = products.filter(Q(sku__icontains=query) | Q(name__icontains=query))
    if status:
        products = products.filter(**STOCK_FILTERS[status])

    rows = [(product, product.available_stock) for product in products]
    return render(request, "inventory/dashboard.html", {
        "rows": rows,
        "query": query,
        "stock_status": status,
        "low_stock_limit": LOW_STOCK_LIMIT,
        "total_products": Product.objects.count() if query or status else len(rows),
    })
