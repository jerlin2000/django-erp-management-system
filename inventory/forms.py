from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from .models import Product, Transaction


class TransactionForm(forms.ModelForm):
    class Meta:
        model = Transaction
        fields = ("product", "kind", "quantity", "unit_price")

    @classmethod
    def for_receipt(cls, product, data=None):
        initial = {"product": product.pk, "kind": "purchase"}
        if product.available_stock <= product.reorder_point and product.target_stock is not None:
            initial["quantity"] = product.target_stock - product.available_stock
        form = cls(data=data, initial=initial)
        for name in ("product", "kind"):
            form.fields[name].disabled = True
            form.fields[name].widget = forms.HiddenInput()
        return form

    def clean(self):
        cleaned = super().clean()
        product = cleaned.get("product")
        quantity = cleaned.get("quantity")
        if self.instance.pk or cleaned.get("kind") != "sale" or product is None or quantity is None:
            return cleaned

        # Both creation entry points validate and save inside the same transaction.
        Product.objects.select_for_update().get(pk=product.pk)
        available = Product.objects.with_available_stock().get(pk=product.pk).available_stock
        if quantity > available:
            self.add_error("quantity", ValidationError(
                _("Only %(available)s units are available."),
                code="insufficient_stock",
                params={"available": max(available, 0)},
            ))
        return cleaned
