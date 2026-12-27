import csv
from io import StringIO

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
        self.assertContains(page, 'action="' + self.url + '"')
        self.assertContains(page, "LAMP · Lamp")
        self.assertEqual(Transaction.objects.count(), 1)

        saved = self.client.post(self.url, {
            "quantity": 9, "unit_price": "4.50",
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
        invalid = self.client.post(self.url, {})
        self.assertTemplateUsed(invalid, "inventory/receive_stock.html")
        self.assertFormError(invalid.context["form"], "unit_price", "This field is required.")
        self.assertEqual(self.client.get(reverse("receive_stock", args=[999])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertFalse(Transaction.objects.exists())

    def test_correction_keeps_sku_and_saves_only_the_confirmed_purchase(self):
        other = Product.objects.create(sku="OTHER", name="Lamp")
        payload = {"quantity": 3, "unit_price": "-1", "kind": "sale", "product": other.pk}
        self.grant("view_transaction")
        self.assertEqual(self.client.post(self.url, payload).status_code, 403)
        self.grant("add_transaction")
        invalid = self.client.post(self.url, payload)
        self.assertTemplateUsed(invalid, "inventory/receive_stock.html")
        self.assertContains(invalid, "LAMP · Lamp")
        self.assertEqual(invalid.context["form"]["quantity"].value(), "3")
        self.assertIn("unit_price", invalid.context["form"].errors)
        self.assertFalse(Transaction.objects.exists())

        saved = self.client.post(self.url, {**payload, "unit_price": "4.50"})
        self.assertRedirects(saved, reverse("movements"))
        receipt = Transaction.objects.get()
        self.assertEqual((receipt.product_id, receipt.kind, receipt.quantity), (self.product.pk, "purchase", 3))

    def test_replenishment_search_limits_results_and_csv_across_pages(self):
        url = reverse("replenishment")
        Product.objects.bulk_create([
            Product(sku=f"FIX-{i:02}", name="Desk lamp", opening_stock=2) for i in range(25)
        ])
        Product.objects.create(sku="DESK", name="Desk", opening_stock=3)
        Product.objects.create(sku="LAMP-FULL", name="Lamp", opening_stock=11)
        query = {"q": "  LaMp  ", "page": 2}
        page = self.client.get(url, query)
        self.assertEqual(page.context["page"].paginator.count, 26)
        self.assertEqual([p.sku for p in page.context["page"]], ["LAMP"])
        self.assertNotContains(page, self.url)
        sku = self.client.get(url, {"q": "fix-11"})
        self.assertEqual([p.sku for p in sku.context["page"]], ["FIX-11"])

        export = self.client.get(url, {**query, "format": "csv"})
        rows = list(csv.reader(StringIO(export.content.decode())))
        self.assertEqual([row[0] for row in rows[1:]], [f"FIX-{i:02}" for i in range(25)] + ["LAMP"])
        self.assertContains(self.client.get(url, {"q": "unmatched"}), "No replenishment items match")
        self.client.logout()
        self.assertEqual(self.client.get(url, {**query, "format": "csv"}).status_code, 302)

    def test_target_needed_filters_replenishment_list_and_export(self):
        url = reverse("replenishment")
        Product.objects.bulk_create([
            Product(sku=f"M-{i:02}", name="Desk lamp", opening_stock=10) for i in range(26)
        ])
        Product.objects.create(sku="FULL", name="Lamp", opening_stock=11)
        Product.objects.create(sku="OTHER", name="Desk")
        filters = {"q": "lamp", "target_needed": "1"}
        page = self.client.get(url, filters)
        self.assertContains(page, 'name="target_needed" value="1" checked')
        self.assertContains(page, "target_needed=1&amp;page=2")
        self.assertEqual(page.context["page"].paginator.count, 26)
        second = self.client.get(url, {**filters, "page": 2})
        self.assertEqual([item.sku for item in second.context["page"]], ["M-25"])

        export = self.client.get(url, {**filters, "page": 2, "format": "csv"})
        rows = list(csv.reader(StringIO(export.content.decode())))
        self.assertEqual([row[0] for row in rows[1:]], [f"M-{i:02}" for i in range(26)])
        Product.objects.filter(target_stock__isnull=True).update(target_stock=20)
        self.assertContains(self.client.get(url, {"target_needed": "1"}), "No replenishment items match")
        self.assertContains(self.client.get(url), "M-00")
        self.client.logout()
        self.assertEqual(self.client.get(url, {**filters, "format": "csv"}).status_code, 302)

    def test_same_name_products_are_distinct_when_recording_a_movement(self):
        other = Product.objects.create(sku="DESK-LAMP", name=self.product.name)
        self.grant("view_transaction")
        self.grant("add_transaction")
        route = reverse("movements")
        page = self.client.get(route)
        for product in (self.product, other):
            self.assertContains(
                page, f'<option value="{product.pk}">{product.sku} · Lamp</option>', html=True,
            )
        saved = self.client.post(route, {
            "product": other.pk, "kind": "purchase", "quantity": 3, "unit_price": "5.00",
        })
        self.assertRedirects(saved, route)
        receipt = Transaction.objects.get()
        self.assertEqual(receipt.product_id, other.pk)

        autocomplete = reverse("admin:autocomplete")
        params = {"app_label": "inventory", "model_name": "transaction", "field_name": "product", "term": "Lamp"}
        self.assertEqual(self.client.get(autocomplete, params).status_code, 403)
        self.grant("view_product")
        results = self.client.get(autocomplete, params).json()["results"]
        self.assertEqual(results, [
            {"id": str(other.pk), "text": "DESK-LAMP · Lamp"},
            {"id": str(self.product.pk), "text": "LAMP · Lamp"},
        ])

    def test_receipt_shows_last_purchase_price_for_this_sku(self):
        self.grant("view_transaction")
        self.grant("add_transaction")
        self.assertNotContains(self.client.get(self.url), "Last purchase on")
        first = Transaction.objects.create(product=self.product, kind="purchase", quantity=2, unit_price="3.25")
        latest = Transaction.objects.create(product=self.product, kind="purchase", quantity=1, unit_price="0.00")
        Transaction.objects.filter(pk=latest.pk).update(created_at=first.created_at)
        Transaction.objects.create(product=self.product, kind="sale", quantity=1, unit_price="9.50")
        other = Product.objects.create(sku="DESK", name=self.product.name)
        Transaction.objects.create(product=other, kind="purchase", quantity=1, unit_price="4.20")

        page = self.client.get(self.url)
        self.assertEqual(page.context["last_purchase"].pk, latest.pk)
        self.assertContains(page, "at 0.00 per unit.")
        self.assertIsNone(page.context["form"]["unit_price"].value())
        invalid = self.client.post(self.url, {"quantity": 1})
        self.assertFormError(invalid.context["form"], "unit_price", "This field is required.")
        self.assertContains(invalid, "at 0.00 per unit.")

        self.assertRedirects(self.client.post(self.url, {"quantity": 1, "unit_price": "3.75"}), reverse("movements"))
        self.assertContains(self.client.get(self.url), "at 3.75 per unit.")

    def test_save_and_return_resumes_filtered_queue_after_a_receipt(self):
        self.grant("view_transaction")
        self.grant("add_transaction")
        self.product.target_stock = None
        self.product.save(update_fields=["target_stock"])
        Product.objects.bulk_create([
            Product(sku=f"DESK-{i:02}", name="Lamp", opening_stock=2) for i in range(25)
        ])
        filters = {"q": "Lamp", "target_needed": "1", "page": "2"}
        queue = reverse("replenishment", query=filters)
        route = reverse("receive_stock", args=[self.product.pk], query=filters)
        self.assertContains(self.client.get(queue), f'<a href="{route}">Receive stock</a>', html=True)
        self.assertContains(self.client.get(route), "Save and return to replenishment")
        data = {"quantity": 8, "return_to": "replenishment"}
        invalid = self.client.post(route, data)
        self.assertContains(invalid, 'action="' + route.replace("&", "&amp;") + '"')
        self.assertFalse(Transaction.objects.exists())

        result = self.client.post(route + "&format=csv", {**data, "unit_price": "2.75"}, follow=True)
        self.assertEqual(result.redirect_chain, [(queue, 302)])
        self.assertTemplateUsed(result, "inventory/replenishment.html")
        self.assertEqual(result.context["page"].number, 1)
        self.assertEqual(result.context["page"].paginator.count, 25)
        self.assertNotContains(result, self.url)
        self.assertEqual(Transaction.objects.get().product_id, self.product.pk)
