"""Render a stock count preview tool; visitors' files never enter this view."""
from django.shortcuts import render
from django.views.decorators.http import require_safe

from inventory.views import inventory_rows
from .demo_modules import REORDER_LEVELS


@require_safe
def stock_import(request):
    stock = [
        {"sku": p.sku, "name": p.name, "quantity": count}
        for p, count in inventory_rows() if p.sku in REORDER_LEVELS
    ]
    response = render(request, "inventory/demo_import.html", {"stock": stock})
    response["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
    )
    return response
