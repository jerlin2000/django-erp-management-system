from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .forms import TransactionForm
from .models import Product, Transaction


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "opening_stock", "available_stock", "reorder_point", "target_stock")
    search_fields = ("sku", "name")
    ordering = ("sku",)

    def get_queryset(self, request):
        return super().get_queryset(request).with_available_stock()

    @admin.display(description=_("Available Stock"), ordering="available_stock")
    def available_stock(self, product):
        return product.available_stock


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    form = TransactionForm
    list_display = ("product", "kind", "quantity", "unit_price", "created_at", "recorded_by")
    list_filter = ("kind", "created_at", ("recorded_by", admin.RelatedOnlyFieldListFilter))
    empty_value_display = _("Unknown")
    search_fields = ("product__sku", "product__name")
    autocomplete_fields = ("product",)
    ordering = ("-created_at", "-pk")
    list_select_related = ("product", "recorded_by")
    readonly_fields = ("recorded_by",)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.recorded_by = request.user
        super().save_model(request, obj, form, change)
