"""Populate the disposable demo database with invented inventory."""
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from inventory.models import Product, Transaction


def seed():
    if settings.ROOT_URLCONF != "erp.demo_urls":
        raise ImproperlyConfigured("Sample data can only be seeded in the demo.")
    rows = [
        ("DEMO-001", "Notebook Pack", 40, 12, 17),
        ("DEMO-002", "Packing Tape", 15, 3, 13),
        ("DEMO-003", "Desk Lamp", 8, 4, 12),
        ("DEMO-004", "Shipping Box", 50, 25, 16),
    ]
    with transaction.atomic():
        for sku, name, opening, bought, sold in rows:
            product, created = Product.objects.get_or_create(sku=sku, defaults={"name": name, "opening_stock": opening})
            if created:
                Transaction.objects.bulk_create([
                    Transaction(product=product, kind="purchase", quantity=bought, unit_price="5.00"),
                    Transaction(product=product, kind="sale", quantity=sold, unit_price="7.00"),
                ])
