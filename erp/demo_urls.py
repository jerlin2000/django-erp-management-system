"""Public showcase routes; Django Admin is deliberately not exposed."""
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import path
from django.views.decorators.http import require_safe
from django.views.i18n import set_language

from inventory.views import inventory_rows


@require_safe
def dashboard(request):
    return render(request, "inventory/dashboard.html", {"rows": inventory_rows(), "public_demo": True})


@require_safe
def health(request):
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [
    path("", dashboard, name="dashboard"),
    path("language/", set_language, name="set_language"),
    path("healthz", health, name="health"),
]
