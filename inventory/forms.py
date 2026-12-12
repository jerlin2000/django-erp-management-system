from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from .models import Product, Transaction


class LedgerDateForm(forms.Form):
    since = forms.DateField(
        label=_("From date"),
        required=False,
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    through = forms.DateField(
        label=_("Through date"),
        required=False,
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    def clean(self):
        cleaned = super().clean()
        since = cleaned.get("since")
        through = cleaned.get("through")
        if since and through and through < since:
            self.add_error("through", _("Through date must be on or after From date."))
        return cleaned


class TransactionForm(forms.ModelForm):
    class Meta:
        model = Transaction
        fields = ("product", "kind", "quantity", "unit_price")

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
