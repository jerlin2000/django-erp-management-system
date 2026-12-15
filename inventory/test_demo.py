"""The live demo is isolated from the staff inventory application."""
from django.test import Client, TestCase, override_settings

from erp.seed_demo import seed
from inventory.models import Product, Transaction
from inventory.views import inventory_rows


@override_settings(ROOT_URLCONF="erp.demo_urls")
class DemoTests(TestCase):
    def test_sample_data_and_public_routes(self):
        seed()
        seed()
        self.assertEqual(Product.objects.count(), 4)
        self.assertEqual(Transaction.objects.count(), 8)
        self.assertEqual([stock for _, stock in inventory_rows()], [35, 5, 0, 59])
        c = Client(enforce_csrf_checks=True)
        home = c.get("/")
        self.assertContains(home, "Read-only demo")
        self.assertContains(home, "DEMO-004")
        self.assertEqual(c.get("/admin/").status_code, 404)
        self.assertEqual(c.get("/healthz").content, b"ok")
        csrf = home.cookies["csrftoken"].value
        self.assertEqual(c.post("/", {"csrfmiddlewaretoken": csrf}).status_code, 405)
        tamil = c.post("/language/", {"language": "ta", "next": "/", "csrfmiddlewaretoken": csrf}, follow=True)
        self.assertEqual(tamil.headers["Content-Language"], "ta")
        self.assertContains(tamil, "குறைந்த இருப்பு")

    def test_search_by_name_sku_and_status(self):
        seed()
        response = self.client.get("/", {"q": "packing TAPE", "stock": "low"})
        self.assertContains(response, "DEMO-002")
        self.assertNotContains(response, "DEMO-001")
        self.assertContains(response, "Showing 1 of 4 products")
        self.assertContains(response, "Clear filters")

        response = self.client.get("/", {"q": "demo-003", "stock": "out"})
        self.assertContains(response, "Desk Lamp")
        self.assertNotContains(response, "Packing Tape")
        self.assertContains(self.client.get("/", {"stock": "unknown"}), "Showing 4 of 4 products")
        self.assertContains(self.client.get("/", {"q": "no match"}), "No products match the filters.")

    def test_filters_stay_when_language_changes(self):
        seed()
        response = self.client.post("/language/", {
            "language": "ta", "next": "/?q=packing&stock=low"
        }, follow=True)
        self.assertRedirects(response, "/?q=packing&stock=low")
        self.assertEqual(response.headers["Content-Language"], "ta")
        self.assertContains(response, "Packing Tape")
        self.assertContains(response, "குறைந்த இருப்பு")
        self.assertNotContains(response, "Shipping Box")

    @override_settings(ROOT_URLCONF="erp.urls")
    def test_normal_dashboard_still_requires_staff_login(self):
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_showcase_routes_and_search_exports(self):
        from erp.demo_modules import MODULES
        seed()
        for key, label in MODULES:
            if key == "assistant":
                continue  # Dedicated preset reports, tested separately.
            with self.subTest(key=key):
                url = f"/modules/{key}/"
                self.assertContains(self.client.get(url), label)
                self.assertEqual(self.client.head(url).status_code, 200)
                self.assertEqual(self.client.post(url).status_code, 405)
                self.assertIn("text/csv", self.client.get(url, {"format": "csv"})["Content-Type"])
        response = self.client.get("/modules/invoices/", {"q": "harbor", "format": "csv"})
        self.assertContains(response, "INV-DEMO-101")
        self.assertNotContains(response, "INV-DEMO-102")
        self.assertContains(response, "59.00")
        self.assertContains(self.client.get("/modules/finance/"), "Outstanding invoices")
        self.assertEqual(self.client.get("/modules/unknown/").status_code, 404)
        self.assertEqual(Transaction.objects.count(), 8)

    @override_settings(ROOT_URLCONF="erp.urls")
    def test_showcase_routes_are_not_mounted_in_private_erp(self):
        self.assertEqual(self.client.get("/modules/sales/").status_code, 404)

    def test_analytics_period_and_export_match(self):
        from datetime import timedelta

        from django.utils import timezone

        seed()
        distant = timezone.now() - timedelta(days=95)
        Transaction.objects.filter(product__sku="DEMO-001").update(created_at=distant)
        url = "/modules/analytics/"
        date = timezone.localtime(distant).date().isoformat()
        self.assertContains(self.client.get(url), date)
        self.assertNotContains(self.client.get(url, {"period": "90"}), date)
        self.assertContains(self.client.get(url, {"period": "365", "format": "csv"}), date)

    def test_inventory_has_per_item_reorder_levels_and_history(self):
        seed()
        page = self.client.get("/", {"q": "DEMO-002", "stock": "low"})
        self.assertContains(page, "Reorder level")
        self.assertContains(page, "/modules/activity/?q=DEMO-002")
        history = self.client.get("/modules/activity/", {"q": "DEMO-002"})
        self.assertContains(history, "Packing Tape")
        self.assertNotContains(history, "Shipping Box")

    def test_invoice_payment_preview_is_calculated_without_saving(self):
        url = "/modules/invoices/INV-DEMO-101/"
        self.assertContains(self.client.get("/modules/invoices/"), url)
        self.assertContains(self.client.get(url, {"amount": "20.50"}), "₹38.50")
        self.assertContains(self.client.get(url, {"amount": "59"}), "₹0.00")
        self.assertContains(self.client.get(url, {"amount": "60"}), "no higher than the balance")
        self.assertContains(self.client.get(url, {"amount": "NaN"}), "Enter a positive amount")
        self.assertContains(self.client.get(url), "₹59.00")
        self.assertEqual(self.client.post(url, {"amount": "10"}).status_code, 405)
        self.assertEqual(self.client.get("/modules/invoices/no-such-invoice/").status_code, 404)

    def test_assistant_demo_uses_sample_totals(self):
        seed()
        url = "/modules/assistant/"
        self.assertContains(self.client.get(url), "not a live AI service")
        self.assertContains(self.client.get(url, {"report": "invoices"}), "₹59.00")
        self.assertContains(self.client.get(url, {"report": "stock"}), "Packing Tape")
        self.assertNotContains(self.client.get(url, {"report": "stock"}), "Shipping Box")
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_shop_preview_calculates_sale_and_restock_without_writes(self):
        seed()
        url = "/shop-walkthrough/"
        self.assertContains(self.client.get("/"), url)
        start = self.client.get(url)
        self.assertContains(start, "Try a sale and restock")
        self.assertNotContains(start, 'data-result="after-sale"')
        preview = self.client.get(url, {"product": "DEMO-002", "sale": 2, "restock": 10})
        self.assertContains(preview, 'data-result="after-sale">3')
        self.assertContains(preview, 'data-result="after-restock">13')
        self.assertContains(preview, "Reorder needed")
        self.assertContains(preview, "Above reorder level")
        self.assertEqual(Transaction.objects.count(), 8)
        self.assertEqual(dict((p.sku, n) for p, n in inventory_rows())["DEMO-002"], 5)
        self.assertEqual(self.client.head(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_shop_excludes_invalid_samples_and_blocks_overselling(self):
        seed()
        url = "/shop-walkthrough/"
        for product, sale, restock, error in (
            ("DEMO-003", 1, 20, "Not enough stock"),
            ("OTHER-001", 1, 10, "Select a valid choice"),
            ("DEMO-002", -1, 10, "greater than or equal to 1"),
            ("DEMO-002", 1, 1000, "less than or equal to 999"),
        ):
            with self.subTest(product=product, sale=sale, restock=restock):
                response = self.client.get(url, {"product": product, "sale": sale, "restock": restock})
                self.assertContains(response, error)
                self.assertNotContains(response, 'data-result="after-sale"')

    @override_settings(ROOT_URLCONF="erp.urls")
    def test_shop_is_not_mounted_in_private_erp(self):
        self.assertEqual(self.client.get("/shop-walkthrough/").status_code, 404)

    def test_shop_walkthrough_uses_tamil_when_selected(self):
        seed()
        self.client.cookies["django_language"] = "ta"
        self.assertContains(self.client.get("/"), "கடைப் பயிற்சியைத் தொடங்குங்கள்")
        response = self.client.get("/shop-walkthrough/", {"product": "DEMO-002", "sale": 2, "restock": 10})
        self.assertEqual(response.headers["Content-Language"], "ta")
        self.assertContains(response, "இருப்பு மாற்றங்களைப் பாருங்கள்")
        self.assertContains(response, "மீண்டும் ஆர்டர் செய்ய வேண்டும்")
        self.assertContains(response, 'data-result="after-restock">13')

    def test_modern_home_groups_all_modules_and_allows_quick_stock_filters(self):
        from erp.demo_modules import MODULES
        seed()
        home = self.client.get("/")
        self.assertTemplateUsed(home, "inventory/demo_dashboard.html")
        self.assertContains(home, "BIZORVIA")
        self.assertContains(home, "All modules")
        self.assertContains(home, '<details class="module-menu">')
        self.assertContains(home, '?stock=out#stock-list')
        groups = [entry for _, group in home.context["demo_groups"] for entry in group]
        self.assertCountEqual(groups, MODULES)
        filtered = self.client.get("/?q=DEMO&stock=out")
        self.assertContains(filtered, "Desk Lamp")
        self.assertNotContains(filtered, "Packing Tape")
        self.assertContains(filtered, "?stock=low&amp;q=DEMO#stock-list")
        filtered_module = self.client.get("/modules/invoices/", {"q": "harbor"})
        self.assertContains(filtered_module, "INV-DEMO-101")
        self.assertNotContains(filtered_module, "INV-DEMO-102")
        self.assertContains(filtered_module, "Download matching CSV")
