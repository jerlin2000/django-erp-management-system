"""Isolated production settings for the public, read-only inventory demo."""
import os
from pathlib import Path

from .settings import *  # noqa: F403

DEBUG = False
SECRET_KEY = os.environ["DJANGO_DEMO_SECRET"]
RENDER_HOST = os.getenv("RENDER_EXTERNAL_HOSTNAME")
ALLOWED_HOSTS = [RENDER_HOST] if RENDER_HOST else ["localhost", "127.0.0.1"]
ROOT_URLCONF = "erp.demo_urls"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
                         "NAME": Path(os.environ["DJANGO_DEMO_DB"]) }}
if RENDER_HOST:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True
    LANGUAGE_COOKIE_SECURE = True
