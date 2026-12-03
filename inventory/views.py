from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Q, Sum
from django.shortcuts import render

from .models import Product


def inventory_rows():
    products = Product.objects.annotate(
        purchased=Sum("transaction__quantity", filter=Q(transaction__kind="purchase"), default=0),
        sold=Sum("transaction__quantity", filter=Q(transaction__kind="sale"), default=0),
    ).order_by("sku")
    return [(product, product.opening_stock + product.purchased - product.sold) for product in products]


@staff_member_required
def dashboard(request):
    return render(request, "inventory/dashboard.html", {"rows": inventory_rows()})
