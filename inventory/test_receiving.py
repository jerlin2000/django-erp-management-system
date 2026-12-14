from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from .models import Product, Transaction


class ReceiveStockTests(TestCase):
    def setUp(self):
        self.clerk = get_user_model().objects.create_user(username="receiver", is_staff=True)
        self.product = Product.objects.create(sku="LAMP", name="Lamp", opening_stock=4, target_stock=20)
        self.url = reverse("receive_stock", args=[self.product.pk])
        self.client.force_login(self.clerk)

    def grant(self, codename):
        self.clerk.user_permissions.add(Permission.objects.get(
            content_type__app_label="inventory", codename=codename,
        ))

    def test_receipt_uses_current_suggestion_and_posts_actual_units(self):
        self.grant("view_transaction")
        self.assertNotContains(self.client.get(reverse("replenishment")), self.url)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.grant("add_transaction")
        self.assertContains(self.client.get(reverse("replenishment")), self.url)
        Transaction.objects.create(product=self.product, kind="sale", quantity=1, unit_price=5)
        page = self.client.get(self.url)
        self.assertEqual(page.context["form"].initial, {
            "product": self.product.pk, "kind": "purchase", "quantity": 17,
        })
        self.assertContains(page, 'action="' + reverse("movements") + '"')
        self.assertContains(page, "LAMP · Lamp")
        self.assertEqual(Transaction.objects.count(), 1)

        saved = self.client.post(reverse("movements"), {
            "product": self.product.pk, "kind": "purchase", "quantity": 9, "unit_price": "4.50",
        })
        self.assertRedirects(saved, reverse("movements"))
        self.assertEqual(Product.objects.with_available_stock().get().available_stock, 12)
        self.assertNotIn("quantity", self.client.get(self.url).context["form"].initial)

    def test_missing_target_and_invalid_requests(self):
        self.grant("add_transaction")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.grant("view_transaction")
        self.product.target_stock = None
        self.product.save()
        self.assertNotIn("quantity", self.client.get(self.url).context["form"].initial)
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.assertEqual(self.client.get(reverse("receive_stock", args=[999])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertFalse(Transaction.objects.exists())
