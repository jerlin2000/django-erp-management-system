#!/bin/sh
set -eu
export DJANGO_SETTINGS_MODULE=erp.demo_settings
export DJANGO_DEMO_SECRET="$(python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())')"
DEMO_DIR="$(mktemp -d)"
export DJANGO_DEMO_DB="$DEMO_DIR/inventory.sqlite3"
python manage.py migrate --run-syncdb --noinput
python manage.py shell -c 'from erp.seed_demo import seed; seed()'
exec gunicorn django.core.wsgi:get_wsgi_application\(\) --bind "0.0.0.0:${PORT:-8000}" --workers 2
