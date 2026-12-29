import csv
from datetime import datetime, timezone
from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils.timezone import override as override_timezone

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

    @override_timezone("Asia/Kolkata")
    def test_calendar_shortcuts_use_local_dates_and_reset_the_previous_filters(self):
        # Still January in UTC, already February in the ledger's time zone.
        instant = datetime(2024, 1, 31, 19, tzinfo=timezone.utc)
        day = "?since=2024-02-01&amp;through=2024-02-01"
        month = "?since=2024-02-01&amp;through=2024-02-29"
        self.assertEqual(self.client.get(self.url + "?since=2024-02-01").status_code, 403)
        self.grant_view()
        with patch("django.utils.timezone.now", return_value=instant):
            page = self.client.get(self.url, {"through": "invalid", "page": 2})
        self.assertContains(page, f'<a href="{day}">Today</a>', html=True)
        self.assertContains(page, f'<a href="{month}">This month</a>', html=True)

        for date_query, end_date in [(day, "2024-02-01"), (month, "2024-02-29")]:
            url = self.url + date_query.replace("&amp;", "&")
            statement = self.client.get(url)
            self.assertContains(statement, f'name="through" value="{end_date}"')
            export = self.client.get(url + "&format=csv")
            rows = list(csv.reader(StringIO(export.content.decode())))
            self.assertEqual([row[1] for row in rows[1:]], ["2024-02-01", end_date])

    @override_timezone("Asia/Kolkata")
    def test_cutoff_uses_local_midnight_and_closing_balance_on_every_page(self):
        params = {"through": "2026-12-10"}
        self.assertEqual(self.client.get(self.url, params).status_code, 403)
        self.grant_view()
        Transaction.objects.bulk_create([
            Transaction(product=self.product, kind="purchase", quantity=1, unit_price=2)
            for _ in range(26)
        ])
        before_midnight = datetime(2026, 12, 10, 18, 29, 59, tzinfo=timezone.utc)
        Transaction.objects.update(created_at=before_midnight)
        sale = Transaction.objects.create(product=self.product, kind="sale", quantity=3, unit_price=4)
        Transaction.objects.filter(pk=sale.pk).update(
            created_at=datetime(2026, 12, 10, 18, 30, tzinfo=timezone.utc),
        )

        first = self.client.get(self.url, params)
        self.assertContains(first, "Closing stock")
        self.assertContains(first, "through=2026-12-10&amp;page=2")
        self.assertEqual(first.context["page"].paginator.count, 26)
        self.assertEqual(first.context["closing_stock"], 31)
        older = self.client.get(self.url, {**params, "page": 2})
        self.assertEqual(older.context["closing_stock"], 31)
        self.assertEqual(older.context["totals"], {"purchased": 26, "sold": 0})
        self.assertEqual([entry.balance for entry in older.context["page"]], [6])
        self.assertEqual(self.client.get(self.url).context["product"].available_stock, 28)

    @override_timezone("Asia/Kolkata")
    def test_period_opening_balance_includes_only_earlier_local_movements(self):
        params = {"since": "2026-12-11", "through": "2026-12-11"}
        self.assertEqual(self.client.get(self.url, params).status_code, 403)
        self.grant_view()
        for instant, kind, quantity in [
            ("2026-12-10T18:29:59+00:00", "purchase", 8),
            ("2026-12-10T18:30:00+00:00", "sale", 3),
            ("2026-12-11T18:29:59+00:00", "purchase", 2),
            ("2026-12-11T18:30:00+00:00", "sale", 1),
        ]:
            entry = Transaction.objects.create(product=self.product, kind=kind, quantity=quantity, unit_price=1)
            Transaction.objects.filter(pk=entry.pk).update(created_at=datetime.fromisoformat(instant))

        period = self.client.get(self.url, params)
        self.assertContains(period, "Units purchased")
        self.assertContains(period, "Units sold")
        self.assertEqual(period.context["totals"], {"purchased": 2, "sold": 3})
        self.assertEqual(period.context["opening_stock"], 13)
        self.assertEqual(period.context["closing_stock"], 12)
        self.assertEqual([entry.balance for entry in period.context["page"]], [12, 10])
        onwards = self.client.get(self.url, {"since": params["since"]})
        self.assertEqual(onwards.context["totals"], {"purchased": 2, "sold": 4})
        self.assertEqual([entry.balance for entry in onwards.context["page"]], [11, 12, 10])
        empty = self.client.get(self.url, {"since": "2026-12-13", "through": "2026-12-14"})
        self.assertEqual(empty.context["totals"], {"purchased": 0, "sold": 0})
        self.assertEqual(empty.context["opening_stock"], 11)
        self.assertEqual(empty.context["closing_stock"], 11)
        self.assertEqual(empty.context["page"].paginator.count, 0)

    @override_timezone("Asia/Kolkata")
    def test_csv_statement_carries_balances_across_pages_and_local_dates(self):
        params = {"since": "2026-12-11", "through": "2026-12-11", "page": 2, "format": "csv"}
        self.assertEqual(self.client.get(self.url, params).status_code, 403)
        self.grant_view()
        self.product.sku = "=SKU"
        self.product.save()
        for moment, kind, count in [
            ("2026-12-10T18:29:59+00:00", "purchase", 1),
            ("2026-12-10T18:30:00+00:00", "purchase", 25),
            ("2026-12-11T18:29:59+00:00", "sale", 1),
            ("2026-12-11T18:30:00+00:00", "sale", 1),
        ]:
            for _ in range(count):
                entry = Transaction.objects.create(product=self.product, kind=kind, quantity=1, unit_price=5)
                Transaction.objects.filter(pk=entry.pk).update(created_at=datetime.fromisoformat(moment))

        response = self.client.get(self.url, params)
        self.assertEqual(response["Content-Disposition"], f'attachment; filename="stock-ledger-{self.product.pk}.csv"')
        rows = list(csv.reader(StringIO(response.content.decode())))
        self.assertEqual(rows[1], ["'=SKU", "2026-12-11", "Opening stock", "", "", "6"])
        self.assertEqual(rows[-1], ["'=SKU", "2026-12-11", "Closing stock", "", "", "30"])
        entries = rows[2:-1]
        self.assertEqual([int(row[5]) for row in entries], [*range(7, 32), 30])
        self.assertEqual(entries[0][1], "2026-12-11T00:00:00+05:30")
        ids = [int(row[3]) for row in entries]
        self.assertEqual(ids, sorted(set(ids)))

    def test_csv_empty_period_and_invalid_dates(self):
        self.grant_view()
        empty = self.client.get(self.url, {"format": "csv"})
        rows = list(csv.reader(StringIO(empty.content.decode())))
        self.assertEqual(len(rows), 3)
        self.assertEqual([row[-1] for row in rows[1:]], ["5", "5"])
        invalid = self.client.get(self.url, {"format": "csv", "since": "2026-02-30"})
        self.assertContains(invalid, "Enter a valid date")
        self.assertNotIn("Content-Disposition", invalid.headers)

    def test_ledger_language_picker_translates_controls_balances_and_range_errors(self):
        self.grant_view()
        Transaction.objects.create(product=self.product, kind="purchase", quantity=1, unit_price=2)
        for language, title, purchased, kind, validation in [
            ("ta", "சரக்கு இருப்புப் பதிவேடு", "கொள்முதல் செய்த அளவு", "கொள்முதல்",
             "இறுதித் தேதி தொடக்கத் தேதிக்கு முன்பாக இருக்கக் கூடாது."),
            ("es", "Registro de existencias", "Unidades compradas", "Compra",
             "La fecha final debe ser igual o posterior a la fecha inicial."),
        ]:
            with self.subTest(language=language):
                response = self.client.post(reverse("set_language"), {
                    "language": language, "next": self.url,
                }, follow=True)
                self.assertEqual(response.headers["Content-Language"], language)
                self.assertContains(response, title)
                self.assertContains(response, purchased)
                self.assertContains(response, f"<td>{kind}</td>", html=True)
                invalid = self.client.get(self.url, {"since": "2026-12-11", "through": "2026-12-10"})
                self.assertContains(invalid, validation)

    def test_inverted_ledger_range_shows_validation_error(self):
        self.grant_view()
        invalid = self.client.get(self.url, {"since": "2026-12-11", "through": "2026-12-10"})
        self.assertFormError(invalid.context["date_form"], "through", "Through date must be on or after From date.")
        self.assertNotContains(invalid, "<table>")

    def test_empty_period_zero_balance_and_invalid_cutoff(self):
        self.grant_view()
        sale = Transaction.objects.create(product=self.product, kind="sale", quantity=5, unit_price=2)
        Transaction.objects.filter(pk=sale.pk).update(
            created_at=datetime(2026, 12, 10, 12, tzinfo=timezone.utc),
        )
        early = self.client.get(self.url, {"through": "2026-12-01"})
        self.assertEqual(early.context["closing_stock"], 5)
        self.assertContains(early, "No transactions yet")
        later = self.client.get(self.url, {"through": "2026-12-12"})
        self.assertEqual(later.context["closing_stock"], 0)
        invalid = self.client.get(self.url, {"through": "2026-02-30"})
        self.assertContains(invalid, "Enter a valid date")
        self.assertNotContains(invalid, "<table>")

    def test_oldest_first_matches_export_order_and_balances_across_pages(self):
        params = {"order": "oldest", "since": "2026-12-01", "through": "2026-12-31"}
        self.assertEqual(self.client.get(self.url, params).status_code, 403)
        self.grant_view()
        prior = Transaction.objects.create(product=self.product, kind="purchase", quantity=4, unit_price=1)
        Transaction.objects.filter(pk=prior.pk).update(created_at=datetime(2026, 11, 15, tzinfo=timezone.utc))
        Transaction.objects.bulk_create([
            Transaction(product=self.product, kind="purchase", quantity=2, unit_price=1) for _ in range(26)
        ])
        self.product.transaction_set.exclude(pk=prior.pk).update(created_at=datetime(2026, 12, 10, tzinfo=timezone.utc))
        first = self.client.get(self.url, params)
        self.assertContains(first, 'name="order" value="oldest" checked')
        self.assertContains(first, '&amp;order=oldest">Today</a>')
        self.assertEqual(first.context["opening_stock"], 9)
        second = self.client.get(self.url, {**params, "page": 2})
        rows = [*first.context["page"], *second.context["page"]]
        self.assertEqual([entry.balance for entry in rows], list(range(11, 62, 2)))
        export = self.client.get(self.url, {**params, "format": "csv"})
        csv_rows = list(csv.DictReader(StringIO(export.content.decode())))[1:-1]
        self.assertEqual([(int(row["Transaction ID"]), int(row["Stock balance"])) for row in csv_rows],
                         [(entry.pk, entry.balance) for entry in rows])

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
        self.assertEqual(response.context["totals"], {"purchased": 50, "sold": 3})
        self.assertEqual(response.context["closing_stock"], 52)
        self.assertEqual(response.context["product"].available_stock, 52)
        rows = list(response.context["page"])
        self.assertEqual([row.balance for row in rows], [52, *range(55, 8, -2)])
        older = self.client.get(self.url, {"page": 2}).context["page"]
        self.assertEqual([row.balance for row in older], [7])
