import csv
from io import StringIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from .models import Product, Transaction


class DashboardLanguageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = get_user_model().objects.create_user(username="warehouse", is_staff=True)
        Product.objects.create(sku="ABC-123", name="Warehouse Widget", opening_stock=3)

    def test_each_language_switches_the_dashboard(self):
        self.client.force_login(self.staff)
        dashboard = reverse("dashboard")

        for code, _ in settings.LANGUAGES:
            with self.subTest(language=code):
                page = self.client.post(
                    reverse("set_language"), {"language": code, "next": dashboard}, follow=True
                )
                self.assertRedirects(page, dashboard)
                self.assertEqual(page.headers["Content-Language"], code)
                self.assertContains(page, "ABC-123")
                self.assertContains(page, "Warehouse Widget")
                if code != "en":
                    self.assertNotContains(page, "ERP Management System")

    def test_translates_stock_status_and_sets_rtl_direction(self):
        self.client.force_login(self.staff)
        switch = reverse("set_language")
        dashboard = reverse("dashboard")

        page = self.client.post(switch, {"language": "ta", "next": dashboard}, follow=True)
        self.assertContains(page, "குறைந்த இருப்பு")

        page = self.client.post(switch, {"language": "ar", "next": dashboard}, follow=True)
        self.assertContains(page, '<html lang="ar" dir="rtl">')

        page = self.client.post(switch, {"language": "en", "next": dashboard}, follow=True)
        self.assertContains(page, '<html lang="en" dir="ltr">')
        self.assertContains(page, "Low Stock")


class InventoryAdminTests(TestCase):
    def test_admin_search_displays_stock_from_purchases_and_sales(self):
        staff = get_user_model().objects.create_superuser(username="inventory-admin")
        widget = Product.objects.create(sku="ABC-123", name="Widget", opening_stock=8)
        Product.objects.create(sku="XYZ-789", name="Unrelated product")
        Transaction.objects.create(product=widget, kind="purchase", quantity=4, unit_price=5)
        Transaction.objects.create(product=widget, kind="sale", quantity=3, unit_price=6)
        self.client.force_login(staff)

        page = self.client.get(reverse("admin:inventory_product_changelist"), {"q": "ABC-123"})
        self.assertEqual(page.status_code, 200)
        products = list(page.context["cl"].result_list)
        self.assertEqual([(p.sku, p.available_stock) for p in products], [("ABC-123", 9)])

        page = self.client.get(
            reverse("admin:inventory_transaction_changelist"),
            {"q": "ABC-123", "kind__exact": "sale"},
        )
        self.assertEqual(page.status_code, 200)
        self.assertEqual([row.kind for row in page.context["cl"].result_list], ["sale"])


class DashboardFilterTests(TestCase):
    def test_filters_stock_after_sales_and_keeps_total_count(self):
        staff = get_user_model().objects.create_user(username="staff", is_staff=True)
        products = [
            Product.objects.create(sku="A-111", name="Widget", opening_stock=11),
            Product.objects.create(sku="A-222", name="Widget Pro", opening_stock=11),
            Product.objects.create(sku="B-333", name="Stand", opening_stock=0),
        ]
        Transaction.objects.create(product=products[1], kind="sale", quantity=1, unit_price=1)
        self.client.force_login(staff)

        for filters, expected in [
            ({"q": "widget", "status": "low-stock"}, [("A-222", 10)]),
            ({"q": "A-111", "status": "in-stock"}, [("A-111", 11)]),
            ({"status": "out-of-stock"}, [("B-333", 0)]),
            ({"q": "missing"}, []),
        ]:
            with self.subTest(filters=filters):
                response = self.client.get(reverse("dashboard"), filters)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    [(item.sku, stock) for item, stock in response.context["rows"]], expected
                )
                self.assertEqual(response.context["total_products"], 3)


class InventoryWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = get_user_model().objects.create_user(username="clerk", is_staff=True)
        cls.product = Product.objects.create(sku="=ITEM", name="Widget", opening_stock=2)

    def grant(self, *permissions):
        self.staff.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="inventory", codename__in=permissions,
        ))
        self.client.force_login(self.staff)

    def test_movement_permissions_and_stock_validation(self):
        route = reverse("movements")
        sale = {"product": self.product.pk, "kind": "sale", "quantity": 3, "unit_price": "1.00"}
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(route).status_code, 403)

        self.grant("view_transaction")
        self.assertNotContains(self.client.get(route), "Record a purchase or sale")
        self.assertEqual(self.client.post(route, sale).status_code, 403)

        self.grant("add_transaction")
        rejected = self.client.post(route, sale)
        self.assertFormError(rejected.context["form"], "quantity", "Only 2 units are available.")
        self.assertFalse(Transaction.objects.exists())
        self.assertRedirects(self.client.post(route, {**sale, "kind": "purchase"}), route)
        self.assertRedirects(self.client.post(route, sale), route)

        history = self.client.get(route, {"q": "widget", "kind": "sale"}).context["page"]
        self.assertEqual([entry.kind for entry in history], ["sale"])
        self.assertEqual(Product.objects.with_available_stock().get().available_stock, 2)

    def test_admin_add_checks_available_stock(self):
        admin = get_user_model().objects.create_superuser(username="stock-admin")
        self.client.force_login(admin)
        response = self.client.post(reverse("admin:inventory_transaction_add"), {
            "product": self.product.pk, "kind": "sale", "quantity": 3, "unit_price": "1.00",
        })
        self.assertContains(response, "Only 2 units are available.")
        self.assertFalse(Transaction.objects.exists())

    def test_physical_count_sheet_exports_blank_counts_for_all_matching_products(self):
        Product.objects.bulk_create([
            Product(sku=f"COUNT-{index:02}", name="Widget", opening_stock=4) for index in range(25)
        ])
        Product.objects.create(sku="EMPTY", name="Widget")
        Product.objects.create(sku="OTHER", name="Cable", opening_stock=2)
        self.product.name = "+Widget"
        self.product.save(update_fields=["name"])
        route = reverse("inventory_export")
        params = {"sheet": "count", "q": "widget", "status": "low-stock", "page": 2}

        outsider = get_user_model().objects.create_user(username="nonstaff")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(route, params).status_code, 302)
        self.client.force_login(self.staff)
        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, f'formaction="{route}" name="sheet" value="count"')
        sheet = self.client.get(route, params)
        self.assertEqual(sheet["Content-Disposition"], 'attachment; filename="stock-count-sheet.csv"')
        rows = list(csv.reader(StringIO(sheet.content.decode())))
        self.assertEqual(rows[0], ["SKU", "Product", "Counted quantity"])
        self.assertEqual(rows[1:], [
            ["'=ITEM", "'+Widget", ""],
            *[[f"COUNT-{index:02}", "Widget", ""] for index in range(25)],
        ])
        empty = self.client.get(route, {**params, "q": "unmatched"})
        self.assertEqual(list(csv.reader(StringIO(empty.content.decode()))), rows[:1])

    def test_printable_count_sheet_includes_every_filtered_product_with_blank_counts(self):
        route = reverse("inventory_export")
        params = {"sheet": "print", "q": "widget", "status": "low-stock", "page": 2}
        self.assertEqual(self.client.get(route, params).status_code, 302)
        self.client.force_login(self.staff)
        products = [Product(sku=f"PRINT-{i:02}", name="Widget", opening_stock=3) for i in range(26)]
        Product.objects.bulk_create(products)
        Product.objects.create(sku="FULL", name="Widget", opening_stock=40)
        Product.objects.create(sku="OTHER", name="Cable", opening_stock=2)
        self.assertContains(self.client.get(reverse("dashboard")), 'name="sheet" value="print"')
        page = self.client.get(route, params)
        self.assertEqual(page["Cache-Control"], "private, no-store")
        self.assertEqual(list(page.context["products"]), [
            (p.sku, p.name) for p in [self.product, *products]
        ])
        self.assertContains(page, '<tr><td>PRINT-25</td><td>Widget</td><td></td></tr>', html=True)
        self.assertContains(self.client.get(route, {**params, "q": "unmatched"}), "No products available")

    def test_product_name_sort_is_shared_by_dashboard_and_exports(self):
        self.client.force_login(self.staff)
        self.product.sku = "W-00"
        self.product.save(update_fields=["sku"])
        Product.objects.bulk_create([
            Product(sku=f"Z-{i:02}", name="apple" if i % 2 else "Apple", opening_stock=2)
            for i in range(25)
        ])
        Product.objects.create(sku="A-00", name="Banana", opening_stock=2)
        Product.objects.create(sku="EXCLUDED", name="Apricot", opening_stock=20)
        params = {"sort": "name", "status": "low-stock", "page": 2}
        expected = [f"Z-{i:02}" for i in range(25)] + ["A-00", self.product.sku]
        dashboard = self.client.get(reverse("dashboard"), params)
        self.assertContains(dashboard, '<option value="name" selected>Product name</option>', html=True)
        self.assertEqual([p.sku for p, stock in dashboard.context["rows"]], expected[25:])
        export_url = reverse("inventory_export")
        printed = self.client.get(export_url, {**params, "sheet": "print"})
        self.assertEqual([sku for sku, name in printed.context["products"]], expected)
        for sheet in ["count", ""]:
            with self.subTest(sheet=sheet):
                response = self.client.get(export_url, {**params, "sheet": sheet})
                rows = csv.DictReader(StringIO(response.content.decode()))
                self.assertEqual([row["SKU"] for row in rows], expected)
        fallback = self.client.get(reverse("dashboard"), {"sort": "unknown"})
        self.assertEqual(fallback.context["rows"][0][0].sku, "A-00")

    def test_count_sheets_can_isolate_negative_balances_for_recount(self):
        self.client.force_login(self.staff)
        zero = Product.objects.create(sku="ZERO", name="Widget")
        negative = Product.objects.create(sku="NEG", name="Widget", opening_stock=4)
        Transaction.objects.create(product=negative, kind="sale", quantity=5, unit_price=1)
        route = reverse("dashboard")
        params = {"status": "negative-stock"}
        page = self.client.get(route, params)
        self.assertContains(page, '<option value="negative-stock" selected>Stock &lt; 0</option>', html=True)
        self.assertEqual(page.context["rows"], [(negative, -1)])
        out = self.client.get(route, {"status": "out-of-stock"})
        self.assertEqual(out.context["rows"], [(negative, -1), (zero, 0)])

        export = reverse("inventory_export")
        printed = self.client.get(export, {**params, "sheet": "print"})
        self.assertEqual(list(printed.context["products"]), [("NEG", "Widget")])
        for sheet in ["count", ""]:
            with self.subTest(sheet=sheet):
                response = self.client.get(export, {**params, "sheet": sheet})
                rows = list(csv.DictReader(StringIO(response.content.decode())))
                self.assertEqual([row["SKU"] for row in rows], ["NEG"])
        Transaction.objects.create(product=negative, kind="purchase", quantity=1, unit_price=1)
        self.assertEqual(self.client.get(route, params).context["rows"], [])

    def test_inventory_export_matches_filters_across_pages(self):
        Product.objects.bulk_create([
            Product(sku=f"ITEM-{index:02}", name="Widget", opening_stock=5)
            for index in range(26)
        ])
        Product.objects.create(sku="OTHER", name="Stapler", opening_stock=12)
        filters = {"q": "widget", "status": "low-stock", "page": 2}
        route = reverse("inventory_export")
        self.assertEqual(self.client.get(route).status_code, 302)
        self.client.force_login(self.staff)

        dashboard = self.client.get(reverse("dashboard"), filters)
        self.assertEqual(len(dashboard.context["rows"]), 2)
        self.assertEqual(dashboard.context["total_products"], 28)

        export = self.client.get(route, filters)
        self.assertEqual(export["Content-Disposition"], 'attachment; filename="inventory.csv"')
        rows = list(csv.reader(StringIO(export.content.decode())))
        self.assertEqual(len(rows), 28)
        self.assertEqual(rows[1], ["'=ITEM", "Widget", "2", "0", "0", "2"])
        self.assertNotIn("OTHER", export.content.decode())


class ReplenishmentTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="planner", is_staff=True)

    def test_replenishment_uses_custom_thresholds_and_actual_stock(self):
        widget = Product.objects.create(
            sku="W-1", name="Widget", opening_stock=18, reorder_point=15, target_stock=25,
        )
        Transaction.objects.create(product=widget, kind="sale", quantity=3, unit_price=1)
        Product.objects.create(sku="S-1", name="Stand", opening_stock=9, reorder_point=5)
        Product.objects.create(sku="C-1", name="Cable", opening_stock=0)
        url = reverse("replenishment")
        self.assertEqual(self.client.get(url, {"format": "csv"}).status_code, 302)
        self.client.force_login(self.staff)

        dashboard = self.client.get(reverse("dashboard"), {"status": "low-stock"})
        self.assertEqual(dashboard.context["reorder_count"], 2)
        self.assertEqual([(p.sku, stock) for p, stock in dashboard.context["rows"]], [("W-1", 15)])
        page = self.client.get(url)
        self.assertContains(page, "Target needed")
        self.assertNotContains(page, "S-1")
        rows = list(csv.reader(StringIO(self.client.get(url, {"format": "csv"}).content.decode())))
        self.assertEqual(rows[1:], [
            ["C-1", "Cable", "0", "10", "", ""],
            ["W-1", "Widget", "15", "15", "25", "10"],
        ])

        Transaction.objects.create(product=widget, kind="purchase", quantity=10, unit_price=1)
        self.assertNotContains(self.client.get(url), "W-1")

    def test_admin_rejects_target_at_reorder_point(self):
        user = get_user_model().objects.create_superuser(username="planner-admin")
        self.client.force_login(user)
        response = self.client.post(reverse("admin:inventory_product_add"), {
            "sku": "BAD", "name": "Invalid", "opening_stock": 0,
            "reorder_point": 12, "target_stock": 12,
        })
        self.assertContains(response, "Target stock must be greater than the reorder point.")
        self.assertFalse(Product.objects.filter(sku="BAD").exists())


class StockLedgerTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="ledger", is_staff=True)
        self.product = Product.objects.create(sku="L-1", name="Cable", opening_stock=5)
        self.url = reverse("stock_ledger", args=[self.product.pk])
        self.client.force_login(self.staff)

    def grant_view(self):
        self.staff.user_permissions.add(Permission.objects.get(
            content_type__app_label="inventory", codename="view_transaction",
        ))

    def test_permission_controls_links_and_direct_access(self):
        self.assertNotContains(self.client.get(reverse("dashboard")), self.url)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.grant_view()
        for route in ["dashboard", "replenishment"]:
            self.assertContains(self.client.get(reverse(route)), self.url)
        self.assertContains(self.client.get(self.url), "No transactions yet")
        self.assertEqual(self.client.get(reverse("stock_ledger", args=[999])).status_code, 404)

    def test_running_balance_spans_pages_and_orders_tied_movements(self):
        self.grant_view()
        purchases = [Transaction(product=self.product, kind="purchase", quantity=2, unit_price=1)
                     for _ in range(25)]
        Transaction.objects.bulk_create(purchases)
        sale = Transaction.objects.create(product=self.product, kind="sale", quantity=3, unit_price=1)
        Transaction.objects.filter(product=self.product).update(created_at=sale.created_at)
        other = Product.objects.create(sku="L-2", name="Cable")
        Transaction.objects.create(product=other, kind="purchase", quantity=100, unit_price=1)

        response = self.client.get(self.url)
        self.assertEqual(response.context["product"].available_stock, 52)
        rows = list(response.context["page"])
        self.assertEqual([row.balance for row in rows], [52, *range(55, 8, -2)])
        older = self.client.get(self.url, {"page": 2}).context["page"]
        self.assertEqual([row.balance for row in older], [7])
