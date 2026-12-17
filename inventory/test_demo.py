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

    def test_workflow_links_and_demo_only_routes(self):
        self.assertContains(self.client.get("/"), "/workflows/")
        self.assertContains(self.client.get("/workflows/"), "Order to payment")
        self.assertContains(self.client.get("/modules/payroll/"), "/workflows/payroll/")
        self.assertEqual(self.client.get("/workflows/unknown/").status_code, 404)
        for url in ("/workflows/", "/workflows/order-to-payment/", "/workflows/payroll/"):
            self.assertEqual(self.client.head(url).status_code, 200)
            self.assertEqual(self.client.post(url).status_code, 405)

    @override_settings(ROOT_URLCONF="erp.urls")
    def test_workflows_not_mounted_on_private_erp(self):
        self.assertEqual(self.client.get("/workflows/").status_code, 404)
        self.assertEqual(self.client.get("/workflows/payroll/").status_code, 404)

    def test_order_to_payment_connects_receipt_stock_and_invoice(self):
        seed()
        url = "/workflows/order-to-payment/"
        data = {"product": "DEMO-002", "received": 10, "sold": 8, "price": "15.00", "paid": "85.00"}
        result = self.client.get(url, data)
        self.assertContains(result, "Sample result")
        self.assertContains(result, "<dd>7</dd>")
        self.assertContains(result, "<dd>120.00</dd>")
        self.assertContains(result, "<dd>35.00</dd>")
        csv = self.client.get(url, {**data, "format": "csv"})
        self.assertEqual(csv.headers["Content-Type"], "text/csv; charset=utf-8")
        self.assertContains(csv, "Balance due (INR),35.00")
        self.assertEqual(Transaction.objects.count(), 8)
        self.assertEqual({p.sku: n for p, n in inventory_rows()}["DEMO-002"], 5)

    def test_trade_workflow_handles_exact_stock_and_full_payment(self):
        seed()
        result = self.client.get("/workflows/order-to-payment/", {
            "product": "DEMO-003", "received": 1, "sold": 1, "price": "0.99", "paid": "0.99"
        })
        self.assertContains(result, "Paid in full")
        self.assertContains(result, "Reorder needed")
        self.assertContains(result, "<dd>0.00</dd>")

    def test_trade_workflow_rejects_bad_quantities_and_unbalanced_invoice(self):
        seed()
        url = "/workflows/order-to-payment/"
        data = {"product": "DEMO-002", "received": 1, "sold": 7, "price": "10", "paid": "0"}
        self.assertContains(self.client.get(url, data), "Units sold cannot exceed available stock.")
        self.assertContains(self.client.get(url, {**data, "sold": 5, "paid": "50.01"}), "Payment cannot exceed")
        bad = self.client.get(url, {**data, "product": "private-001", "price": "NaN", "format": "csv"})
        self.assertNotContains(bad, "Download sample CSV")

    def test_payroll_prorates_and_rejects_invalid_input(self):
        url = "/workflows/payroll/"
        data = {"employee": "EMP-DEMO-01", "workdays": 20, "unpaid": 2, "allowance": "500", "deduction": "200"}
        result = self.client.get(url, data)
        self.assertContains(result, "<dd>16500.00</dd>")
        csv = self.client.get(url, {**data, "format": "csv"})
        self.assertContains(csv, "Net sample pay (INR),16500.00")
        self.assertContains(self.client.get(url, {**data, "workdays": 7, "unpaid": 1}), "<dd>2571.43</dd>")
        self.assertContains(self.client.get(url, {**data, "unpaid": 21}), "Unpaid days cannot exceed")
        self.assertContains(self.client.get(url, {**data, "deduction": "20000"}), "The deduction cannot exceed")

    def test_workflow_tamil_labels_and_same_calculation(self):
        self.client.cookies["django_language"] = "ta"
        self.assertContains(self.client.get("/workflows/"), "செயல்முறை பயிற்சி")
        payroll = self.client.get("/workflows/payroll/", {
            "employee": "EMP-DEMO-01", "workdays": 20, "unpaid": 2, "allowance": "500", "deduction": "200"
        })
        self.assertEqual(payroll.headers["Content-Language"], "ta")
        self.assertContains(payroll, "மாதிரி நிகர ஊதியம்")
        self.assertContains(payroll, "<dd>16500.00</dd>")

    def test_stock_import_is_preview_only_and_uses_sample_inventory(self):
        seed()
        url = "/inventory/import-preview/"
        self.assertContains(self.client.get("/"), url)
        response = self.client.get(url)
        self.assertContains(response, "Stock count preview")
        self.assertContains(response, '"sku": "DEMO-002", "name": "Packing Tape", "quantity": 5')
        self.assertIn("connect-src 'none'", response["Content-Security-Policy"])
        self.assertIn("form-action 'none'", response["Content-Security-Policy"])
        self.assertEqual(self.client.post(url, {"csv": "sku,counted_stock\nDEMO-002,90"}).status_code, 405)
        self.assertEqual(Transaction.objects.count(), 8)

    @override_settings(ROOT_URLCONF="erp.urls")
    def test_stock_import_is_not_a_production_route(self):
        self.assertEqual(self.client.get("/inventory/import-preview/").status_code, 404)


@override_settings(ROOT_URLCONF="erp.demo_urls")
class DemoInstallTests(TestCase):
    def test_install_page_and_manifest(self):
        page = self.client.get("/install/")
        self.assertContains(page, "Add to Home screen")
        self.assertContains(page, 'href="/demo.webmanifest"')
        self.assertContains(page, 'register("/demo-sw.js")')
        response = self.client.get("/demo.webmanifest")
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        manifest = response.json()
        self.assertEqual((manifest["start_url"], manifest["scope"], manifest["display"]),
                         ("/", "/", "standalone"))
        self.assertEqual([icon["sizes"] for icon in manifest["icons"]], ["192x192", "512x512"])
        for icon in manifest["icons"]:
            asset = self.client.get(icon["src"])
            self.assertEqual(asset.status_code, 200)
            self.assertEqual(asset["Content-Type"], "image/png")
            asset.close()

    def test_only_demo_routes_are_installable(self):
        for route in ("/install/", "/demo.webmanifest", "/demo-sw.js", "/app-icon-192.png"):
            self.assertEqual(self.client.post(route).status_code, 405)
            with self.settings(ROOT_URLCONF="erp.urls"):
                self.assertEqual(self.client.get(route).status_code, 404)
        self.assertEqual(self.client.get("/app-icon-100.png").status_code, 404)


@override_settings(ROOT_URLCONF="erp.demo_urls")
class DemoMobileNavigationTests(TestCase):
    def test_current_tab_and_module_directory(self):
        for path, target, current in [
            ("/", "/", "page"),
            ("/shop-walkthrough/", "/shop-walkthrough/", "page"),
            ("/workflows/order-to-payment/", "/workflows/", "location"),
            ("/modules/", "/modules/", "page"),
            ("/modules/sales/", "/modules/", "location"),
        ]:
            page = self.client.get(path)
            self.assertContains(page, 'aria-label="Quick navigation"')
            self.assertContains(page, f'href="{target}" aria-current="{current}"')
        directory = self.client.get("/modules/")
        for path in ("/modules/sales/", "/modules/invoices/", "/modules/assistant/"):
            self.assertContains(directory, f'href="{path}"')
        self.assertEqual(self.client.post("/modules/").status_code, 405)

    def test_tamil_labels(self):
        self.client.cookies["django_language"] = "ta"
        self.assertContains(self.client.get("/modules/"), "மாதிரிக் கடை")
