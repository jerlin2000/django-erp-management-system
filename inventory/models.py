from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q, Sum
from django.utils.translation import gettext_lazy as _


class ProductQuerySet(models.QuerySet):
    def with_available_stock(self):
        return self.annotate(
            purchased=Sum("transaction__quantity", filter=Q(transaction__kind="purchase"), default=0),
            sold=Sum("transaction__quantity", filter=Q(transaction__kind="sale"), default=0),
        ).annotate(available_stock=F("opening_stock") + F("purchased") - F("sold"))


class Product(models.Model):
    sku = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=150)
    opening_stock = models.PositiveIntegerField(default=0)
    reorder_point = models.PositiveIntegerField(default=10)
    target_stock = models.PositiveIntegerField(
        null=True, blank=True,
        help_text=_("Set the desired stock level after replenishment."),
    )
    objects = ProductQuerySet.as_manager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(target_stock__isnull=True) | Q(target_stock__gt=F("reorder_point")),
                name="inventory_target_above_reorder_point",
                violation_error_message=_("Target stock must be greater than the reorder point."),
            ),
        ]

    def __str__(self):
        return self.name


class Transaction(models.Model):
    product = models.ForeignKey(Product,on_delete=models.PROTECT)
    kind = models.CharField(max_length=8, choices=[("purchase", _("Purchase")), ("sale", _("Sale"))])
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=12,decimal_places=2,validators=[MinValueValidator(0)])
    created_at = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
        verbose_name=_("Recorded by"),
    )

    @property
    def line_total(self):
        return self.quantity * self.unit_price
