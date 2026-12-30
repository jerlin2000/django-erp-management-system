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


class MovementRecorderTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.clerk = users.create_user(username="receiving-clerk", is_staff=True)
        self.admin = users.create_superuser(username="supervisor")
        self.product = Product.objects.create(sku="TRACK", name="Tracked item", opening_stock=5)
        self.payload = {
            "product": self.product.pk, "kind": "sale", "quantity": 2, "unit_price": "3.00",
            "recorded_by": self.admin.pk,
        }
        self.client.force_login(self.clerk)

    def test_recorder_comes_from_authenticated_user_and_is_visible_in_history(self):
        url = reverse("movements")
        self.clerk.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="inventory", codename__in=["view_transaction", "add_transaction"],
        ))
        self.assertRedirects(self.client.post(url, self.payload), url)
        entry = Transaction.objects.get()
        self.assertEqual(entry.recorded_by, self.clerk)
        self.assertContains(self.client.get(url), self.clerk.username)
        self.assertContains(self.client.get(reverse("stock_ledger", args=[self.product.pk])), self.clerk.username)

        self.client.force_login(self.admin)
        edit = reverse("admin:inventory_transaction_change", args=[entry.pk])
        self.assertEqual(self.client.post(edit, {**self.payload, "quantity": 1}).status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.recorded_by, self.clerk)
        self.clerk.delete()
        entry.refresh_from_db()
        self.assertIsNone(entry.recorded_by)
        self.assertContains(self.client.get(url), "Unknown")
        self.assertEqual(Product.objects.with_available_stock().get().available_stock, 4)

    def test_admin_creation_records_admin_and_permission_denial_records_nothing(self):
        route = reverse("admin:inventory_transaction_add")
        self.assertEqual(self.client.post(reverse("movements"), self.payload).status_code, 403)
        self.assertEqual(self.client.post(route, self.payload).status_code, 403)
        self.assertFalse(Transaction.objects.exists())
        self.client.force_login(self.admin)
        response = self.client.post(route, {**self.payload, "recorded_by": self.clerk.pk})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Transaction.objects.get().recorded_by, self.admin)

    def test_admin_recorder_filter_lists_contributors_and_unknown_entries(self):
        url = reverse("admin:inventory_transaction_changelist")
        unused = get_user_model().objects.create_user(username="unused-staff", is_staff=True)
        for kind, recorder in [("purchase", self.clerk), ("sale", self.clerk),
                               ("purchase", self.admin), ("sale", None)]:
            Transaction.objects.create(product=self.product, kind=kind, quantity=1, unit_price=2,
                                       recorded_by=recorder)
        params = {"recorded_by__id__exact": self.clerk.pk, "kind__exact": "sale", "q": "TRACK"}
        self.assertEqual(self.client.get(url, params).status_code, 403)
        self.clerk.user_permissions.add(Permission.objects.get(
            content_type__app_label="inventory", codename="view_transaction",
        ))
        page = self.client.get(url, params)
        self.assertContains(page, "recorded_by__isnull=True")
        self.assertContains(page, self.admin.username)
        self.assertNotContains(page, unused.username)
        self.assertEqual([(r.kind, r.recorded_by_id) for r in page.context["cl"].result_list],
                         [("sale", self.clerk.pk)])
        legacy = self.client.get(url, {"recorded_by__isnull": "True"})
        self.assertContains(legacy, "Unknown")
        self.assertEqual([r.recorded_by_id for r in legacy.context["cl"].result_list], [None])

    def test_history_filters_by_recorder_alongside_product_and_type(self):
        route = reverse("movements")
        self.assertEqual(self.client.get(route, {"recorder": "mine"}).status_code, 403)
        self.clerk.user_permissions.add(Permission.objects.get(
            content_type__app_label="inventory", codename="view_transaction",
        ))
        other = Product.objects.create(sku="OTHER", name="Other item")
        for product, kind, actor in [
            (self.product, "purchase", self.clerk),
            (self.product, "purchase", self.admin),
            (self.product, "purchase", None),
            (self.product, "sale", self.clerk),
            (other, "purchase", self.clerk),
        ]:
            Transaction.objects.create(
                product=product, kind=kind, recorded_by=actor, quantity=1, unit_price=1,
            )

        for selection, expected in [
            ("mine", [self.clerk.pk]),
            ("unknown", [None]),
            ("", [None, self.admin.pk, self.clerk.pk]),
        ]:
            with self.subTest(recorder=selection):
                response = self.client.get(route, {"q": "TRACK", "kind": "purchase", "recorder": selection})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'name="recorder"')
                self.assertEqual([entry.recorded_by_id for entry in response.context["page"]], expected)

    def test_read_only_movement_export_includes_all_filtered_pages(self):
        url = reverse("movements")
        filters = {"q": "TRACK", "kind": "purchase", "recorder": "mine", "page": 2, "format": "csv"}
        self.assertEqual(self.client.get(url, filters).status_code, 403)
        self.clerk.user_permissions.add(Permission.objects.get(
            content_type__app_label="inventory", codename="view_transaction",
        ))
        self.clerk.username = "=clerk"
        self.clerk.save()
        self.product.name = "+Tracked, item"
        self.product.save()
        other = Product.objects.create(sku="OTHER", name="Other")
        for product, kind, recorder, count in [
            (self.product, "purchase", self.clerk, 26),
            (self.product, "sale", self.clerk, 1),
            (self.product, "purchase", None, 1),
            (other, "purchase", self.clerk, 1),
        ]:
            Transaction.objects.bulk_create([
                Transaction(product=product, kind=kind, recorded_by=recorder, quantity=1, unit_price="3.20")
                for _ in range(count)
            ])

        response = self.client.get(url, filters)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="stock-movements.csv"')
        rows = list(csv.reader(StringIO(response.content.decode())))
        self.assertEqual(len(rows), 27)
        self.assertEqual([int(row[0]) for row in rows[1:]], list(
            Transaction.objects.filter(product=self.product, recorded_by=self.clerk, kind="purchase")
            .order_by("-created_at", "-pk").values_list("pk", flat=True)
        ))
        self.assertEqual(rows[1][2:], ["TRACK", "'+Tracked, item", "purchase", "1", "3.20", "'=clerk", "3.20"])
        unknown = self.client.get(url, {**filters, "recorder": "unknown"})
        legacy_rows = list(csv.reader(StringIO(unknown.content.decode())))
        self.assertEqual(len(legacy_rows), 2)
        self.assertEqual(legacy_rows[1][legacy_rows[0].index("Recorded by")], "")

    def test_lookup_by_exported_transaction_id(self):
        route = reverse("movements")
        matching = Transaction.objects.create(product=self.product, kind="purchase", quantity=2, unit_price=1)
        Transaction.objects.create(product=self.product, kind="purchase", quantity=2, unit_price=1)
        params = {"transaction_id": str(matching.pk)}
        self.assertEqual(self.client.get(route, params).status_code, 403)
        self.clerk.user_permissions.add(Permission.objects.get(
            content_type__app_label="inventory", codename="view_transaction",
        ))
        page = self.client.get(route, params)
        self.assertEqual(list(page.context["page"]), [matching])
        self.assertContains(page, f"<td>{matching.pk}</td>", html=True)
        export = self.client.get(route, {**params, "format": "csv"})
        rows = list(csv.reader(StringIO(export.content.decode())))
        self.assertEqual([row[0] for row in rows], ["Transaction ID", str(matching.pk)])
        mismatch = self.client.get(route, {**params, "kind": "sale"})
        self.assertContains(mismatch, "No matching transactions")

        for invalid_id in ("abc", "0", str(2**63)):
            with self.subTest(invalid_id=invalid_id):
                invalid = self.client.get(route, {"transaction_id": invalid_id, "format": "csv"})
                self.assertIn("transaction_id", invalid.context["lookup"].errors)
                self.assertNotIn("Content-Disposition", invalid.headers)
                self.assertEqual(invalid.context["page"].paginator.count, 0)

    def test_movement_line_totals_match_history_and_csv(self):
        url = reverse("movements")
        self.clerk.user_permissions.add(Permission.objects.get(
            content_type__app_label="inventory", codename="view_transaction",
        ))
        for kind, quantity, price, expected in [
            ("purchase", 3, "2.35", "7.05"),
            ("sale", 4, "0.10", "0.40"),
            ("purchase", 8, "0.00", "0.00"),
        ]:
            with self.subTest(kind=kind, price=price):
                entry = Transaction.objects.create(
                    product=self.product, kind=kind, quantity=quantity, unit_price=price,
                )
                params = {"transaction_id": entry.pk}
                self.assertContains(self.client.get(url, params), f"<td>{expected}</td>", html=True)
                response = self.client.get(url, {**params, "format": "csv"})
                rows = list(csv.DictReader(StringIO(response.content.decode())))
                self.assertEqual([row["Line total"] for row in rows], [expected])
