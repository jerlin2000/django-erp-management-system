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
