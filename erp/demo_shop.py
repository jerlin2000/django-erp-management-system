"""Counter walkthrough using public sample inventory, with no writes."""
from django import forms
from django.shortcuts import render
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_safe

from inventory.views import inventory_rows

from .demo_modules import REORDER_LEVELS


class StockPreview(forms.Form):
    product = forms.ChoiceField(label=_("Sample product"))
    sale = forms.IntegerField(label=_("Units to sell"), min_value=1, max_value=999)
    restock = forms.IntegerField(label=_("Units to receive after the sale"), min_value=0, max_value=999)

    def __init__(self, products, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].choices = [
            (sku, f"{product.name} ({sku})") for sku, (product, _) in products.items()
        ]


@require_safe
def shop_walkthrough(request):
    products = {product.sku: (product, stock) for product, stock in inventory_rows()
                if product.sku in REORDER_LEVELS}
    form = StockPreview(products, request.GET or None, initial={
        "product": "DEMO-002", "sale": 2, "restock": 10,
    })
    result = None
    if form.is_valid():
        sku = form.cleaned_data["product"]
        product, opening = products[sku]
        sale = form.cleaned_data["sale"]
        restock = form.cleaned_data["restock"]
        if sale > opening:
            form.add_error("sale", _("Not enough stock. Pick a smaller sale or a different product."))
        else:
            after_sale = opening - sale
            reorder = REORDER_LEVELS[sku]
            result = {
                "product": product, "opening": opening, "sale": sale,
                "after_sale": after_sale, "reorder": reorder, "reorder_needed": after_sale <= reorder,
                "restock": restock, "final": after_sale + restock,
                "still_low": after_sale + restock <= reorder,
            }
    return render(request, "inventory/demo_shop.html", {"form": form, "result": result})
