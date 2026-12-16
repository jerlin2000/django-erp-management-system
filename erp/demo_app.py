"""Installable shell for the public demo only; no private or offline data."""
from pathlib import Path

from django.http import FileResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_safe

ASSETS = Path(__file__).with_name("demo_app_assets")


@require_safe
def install(request):
    return render(request, "inventory/demo_install.html")


@require_safe
def manifest(request):
    home = reverse("dashboard")
    icons = [
        {"src": reverse("demo_app_icon", args=[size]), "sizes": f"{size}x{size}",
         "type": "image/png", "purpose": "any" if size == 192 else "any maskable"}
        for size in (192, 512)
    ]
    return JsonResponse({
        "id": home, "name": "BIZORVIA ERP Demo", "short_name": "BIZORVIA Demo",
        "description": "Try inventory, sales, and payroll with fictional sample data.",
        "start_url": home, "scope": home, "display": "standalone",
        "theme_color": "#102a22", "background_color": "#f4f8f5",
        "icons": icons,
    }, content_type="application/manifest+json")


@require_safe
def icon(request, size):
    return FileResponse((ASSETS / f"icon-{size}.png").open("rb"), content_type="image/png")


@require_safe
def worker(request):
    response = FileResponse((ASSETS / "demo-sw.js").open("rb"),
                            content_type="text/javascript; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response
