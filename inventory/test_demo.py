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

    @override_settings(ROOT_URLCONF="erp.urls")
    def test_normal_dashboard_still_requires_staff_login(self):
        self.assertEqual(self.client.get("/").status_code, 302)
