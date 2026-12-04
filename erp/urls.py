from django.contrib import admin
from django.urls import path
from django.views.i18n import set_language

from inventory.views import dashboard, export_inventory, movements, replenishment

urlpatterns = [
    path("admin/", admin.site.urls),
    path("language/", set_language, name="set_language"),
    path("", dashboard, name="dashboard"),
    path("inventory/replenishment/", replenishment, name="replenishment"),
    path("inventory/export/", export_inventory, name="inventory_export"),
    path("inventory/movements/", movements, name="movements"),
]
