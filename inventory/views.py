from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render

from .models import Product


@staff_member_required
def dashboard(request):
    products = Product.objects.with_available_stock().order_by("sku")
    rows = [(product, product.available_stock) for product in products]
    return render(request, "inventory/dashboard.html", {"rows": rows})
