"""Public showcase routes; Django Admin is deliberately not exposed."""
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import path
from django.views.decorators.http import require_safe
from django.views.i18n import set_language
from django.utils.translation import gettext as _

from inventory.views import inventory_rows
from .demo_modules import MODULES, module


@require_safe
def dashboard(request):
    all_rows = inventory_rows()
    query = request.GET.get("q", "").strip()[:100]
    selected = request.GET.get("stock", "")
    statuses = {
        "": _("All stock levels"),
        "in": _("In Stock"),
        "low": _("Low Stock"),
        "out": _("Out of Stock"),
    }
    if selected not in statuses:
        selected = ""

    def status(units):
        return "in" if units > 10 else "low" if units > 0 else "out"

    search = query.casefold()
    rows = [
        (product, units) for product, units in all_rows
        if (not selected or status(units) == selected)
        and (not search or search in product.sku.casefold() or search in product.name.casefold())
    ]
    return render(request, "inventory/dashboard.html", {
        "rows": rows,
        "public_demo": True,
        "modules": MODULES,
        "total_products": len(all_rows),
        "low_products": sum(status(units) == "low" for _, units in all_rows),
        "out_products": sum(status(units) == "out" for _, units in all_rows),
        "stock_statuses": statuses.items(),
        "selected_stock": selected,
        "inventory_query": query,
    })


@require_safe
def health(request):
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [
    path("", dashboard, name="dashboard"),
    path("modules/<slug:key>/", module, name="demo_module"),
    path("language/", set_language, name="set_language"),
    path("healthz", health, name="health"),
]
