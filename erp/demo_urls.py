"""Public showcase routes; Django Admin is deliberately not exposed."""
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import path, re_path
from django.views.decorators.http import require_safe
from django.views.i18n import set_language
from django.utils.translation import gettext as _

from inventory.views import inventory_rows
from .demo_modules import DEMO_GROUPS, REORDER_LEVELS, assistant_demo, invoice, module
from . import demo_app
from .demo_import import stock_import
from .demo_shop import shop_walkthrough
from .demo_workflows import hub, workflow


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

    def status(product, units):
        if units <= 0:
            return "out"
        return "low" if units <= REORDER_LEVELS.get(product.sku, 5) else "in"

    search = query.casefold()
    rows = [
        (product, units) for product, units in all_rows
        if (not selected or status(product, units) == selected)
        and (not search or search in product.sku.casefold() or search in product.name.casefold())
    ]
    return render(request, "inventory/demo_dashboard.html", {
        "rows": rows,
        "demo_inventory_details": [(p, n, REORDER_LEVELS.get(p.sku, 5), statuses[status(p, n)]) for p, n in rows],
        "demo_groups": DEMO_GROUPS,
        "total_products": len(all_rows),
        "low_products": sum(status(p, units) == "low" for p, units in all_rows),
        "out_products": sum(status(p, units) == "out" for p, units in all_rows),
        "stock_statuses": statuses.items(),
        "selected_stock": selected,
        "inventory_query": query,
    })


@require_safe
def module_index(request):
    return render(request, "inventory/demo_module_index.html", {"demo_groups": DEMO_GROUPS})


@require_safe
def health(request):
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [
    path("", dashboard, name="dashboard"),
    path("install/", demo_app.install, name="demo_install"),
    path("demo.webmanifest", demo_app.manifest, name="demo_manifest"),
    re_path(r"^app-icon-(?P<size>192|512)\.png$", demo_app.icon, name="demo_app_icon"),
    path("demo-sw.js", demo_app.worker, name="demo_app_worker"),
    path("shop-walkthrough/", shop_walkthrough, name="demo_shop"),
    path("workflows/", hub, name="demo_workflows"),
    path("inventory/import-preview/", stock_import, name="demo_import"),
    path("workflows/<slug:kind>/", workflow, name="demo_workflow"),
    path("modules/", module_index, name="demo_module_index"),
    path("modules/assistant/", assistant_demo, name="demo_assistant"),
    path("modules/invoices/<slug:number>/", invoice, name="demo_invoice"),
    path("modules/<slug:key>/", module, name="demo_module"),
    path("language/", set_language, name="set_language"),
    path("healthz", health, name="health"),
]
